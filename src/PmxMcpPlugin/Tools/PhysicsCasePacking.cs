using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using PEPlugin.Pmd;
using PEPlugin.Pmx;

namespace PmxMcp
{
    internal static class PhysicsCasePacking
    {
        private static readonly Encoding VmdNames = Encoding.GetEncoding(932,
            EncoderFallback.ExceptionFallback, DecoderFallback.ExceptionFallback);
        private static readonly Encoding Windows932 = Encoding.GetEncoding(932);
        private static readonly Encoding Replacement932 = Encoding.GetEncoding(932,
            new EncoderReplacementFallback("?"), DecoderFallback.ReplacementFallback);

        internal static IPXPmx Build(IPXPmx template, HashSet<string> motionNames,
            IList<Dictionary<string, object>> cases, out Dictionary<string, object> tracks)
        {
            if (cases == null || cases.Count == 0) throw new McpToolException("Supply at least one case.");
            var local = Classify(template);
            var reserved = new HashSet<string>(template.Bone.Select(b => b.Name), StringComparer.OrdinalIgnoreCase);
            reserved.UnionWith(motionNames);
            for (int i = 0; i < template.Bone.Count; i++)
            {
                var bone = template.Bone[i];
                reserved.Add(bone.NameE);
                if (local[i] && InputDrivesCopiedBone(bone.Name, motionNames))
                    throw Unsupported("input VMD animates a copied bone: " + bone.Name);
            }
            var collisions = new CollisionGroups();
            tracks = new Dictionary<string, object>(StringComparer.Ordinal);
            IPXPmx all = null;
            int nextAlias = 0;
            // A PMX stream round trip preserves weights, face references, body offsets,
            // and joint frames without aliasing mutable SDK objects across trials.
            using (var bytes = new MemoryStream())
            {
                template.ToStream(bytes);
                foreach (var item in cases)
                {
                    string label = item.ContainsKey("name") ? item["name"] as string : null;
                    if (string.IsNullOrWhiteSpace(label) || tracks.ContainsKey(label))
                        throw new McpToolException("Cases need unique nonempty names.");
                    var copy = PmxRef.Builder.Pmx();
                    bytes.Position = 0;
                    copy.FromStream(bytes);
                    copy.FilePath = template.FilePath;
                    object parameters;
                    if (item.TryGetValue("parameters", out parameters) && parameters != null)
                    {
                        var patch = parameters as Dictionary<string, object>;
                        if (patch == null) throw new McpToolException("Expected an object or null for parameters in " + label);
                        PhysicsBatchTools.CheckFields(patch);
                        PhysicsBatchTools.Apply(copy, patch);
                    }
                    collisions.Include(copy.Body, label);
                    var names = new Dictionary<string, string>(StringComparer.Ordinal);
                    for (int i = 0; i < copy.Bone.Count; i++)
                    {
                        if (!local[i]) continue;
                        string alias;
                        do { alias = "p" + (++nextAlias).ToString("x"); } while (!reserved.Add(alias));
                        var bone = copy.Bone[i];
                        names.Add(bone.Name, alias);
                        bone.Name = alias;
                        bone.NameE = alias;
                    }
                    tracks.Add(label, names);
                    if (all == null) all = copy;
                    else Append(all, copy, local, label);
                }
            }
            return all;
        }

        private static McpToolException Unsupported(string why)
        {
            return new McpToolException("Cannot pack: " + why);
        }

        // Descendants of physics-driven bones must stay with their own case, even
        // when they carry no rigid body (for example, a tip marker on a pigtail).
        private static bool[] Classify(IPXPmx model)
        {
            if (model.Morph.Count != 0 || model.SoftBody.Count != 0)
                throw Unsupported("the template uses morphs or soft bodies.");
            if (model.Vertex.Count == 0 || model.Bone.Count == 0)
                throw Unsupported("the template needs a skinned mesh and skeleton.");
            var occupied = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var indices = new Dictionary<IPXBone, int>();
            var local = new bool[model.Bone.Count];
            var children = new List<int>[local.Length];
            var queue = new Queue<int>();
            for (int i = 0; i < local.Length; i++)
            {
                var b = model.Bone[i];
                if (b.IsIK || b.IsAppendRotation || b.IsAppendTranslation || b.IsExternal)
                    throw Unsupported("IK, append transforms or external parent on bone " + b.Name);
                if (string.IsNullOrEmpty(b.Name) || b.Name.IndexOf('\0') >= 0 || !occupied.Add(b.Name))
                    throw Unsupported("bone names must be nonempty, unique and contain no NUL: " + b.Name);
                indices.Add(b, i);
                children[i] = new List<int>();
            }
            for (int i = 0; i < local.Length; i++)
            {
                var parent = model.Bone[i].Parent;
                if (parent == null) queue.Enqueue(i);
                else children[indices[parent]].Add(i);
            }
            foreach (var b in model.Body)
            {
                if (b.Mode == BodyMode.Static) continue;
                if (b.Bone == null) throw Unsupported("a dynamic rigid body has no linked bone: " + b.Name);
                local[indices[b.Bone]] = true;
            }
            if (!local.Contains(true)) throw Unsupported("no physics-driven bones found.");
            int visited = 0;
            while (queue.Count > 0)
            {
                int i = queue.Dequeue();
                visited++;
                foreach (int child in children[i])
                {
                    local[child] |= local[i];
                    queue.Enqueue(child);
                }
            }
            if (visited != local.Length) throw Unsupported("the bone parent hierarchy contains a cycle.");
            for (int i = 0; i < local.Length; i++)
                if (!local[i] && !FitsVmd(model.Bone[i].Name))
                    throw Unsupported("shared driver name does not fit the 15-byte CP932 VMD field: " + model.Bone[i].Name);
            return local;
        }

        private static bool FitsVmd(string name)
        {
            if (string.IsNullOrEmpty(name) || name.IndexOf('\0') >= 0) return false;
            try
            {
                var bytes = VmdNames.GetBytes(name);
                return bytes.Length <= 15 && VmdNames.GetString(bytes) == name;
            }
            catch (EncoderFallbackException) { return false; }
        }

        private static bool InputDrivesCopiedBone(string name, HashSet<string> motionNames)
        {
            if (motionNames.Contains(name)) return true;
            if (FitsVmd(name)) return false;
            // Some VMD writers use Windows best-fit mappings; others substitute
            // '?'. Either spelling could be a motion for this original PMX bone.
            if (MatchesEncodedField(name, motionNames)) return true;
            // .NET 4.x may emit two question marks for an unrepresentable UTF-16
            // surrogate pair. Writers such as Python substitute once per scalar.
            string scalars = System.Text.RegularExpressions.Regex.Replace(name, @"[\uD800-\uDBFF][\uDC00-\uDFFF]", "?");
            return scalars != name && MatchesEncodedField(scalars, motionNames);
        }

        private static bool MatchesEncodedField(string name, HashSet<string> motionNames)
        {
            return ContainsFixedField(Windows932.GetBytes(name), motionNames)
                || ContainsFixedField(Replacement932.GetBytes(name), motionNames);
        }

        private static bool ContainsFixedField(byte[] bytes, HashSet<string> motionNames)
        {
            int size = Math.Min(bytes.Length, 15);
            // The track reader also uses the Windows decoder. A raw 15-byte cut
            // can finish with a single dangling lead byte, yielding a fallback.
            if (motionNames.Contains(Windows932.GetString(bytes, 0, size))) return true;
            if (bytes.Length <= size) return false;
            int i = 0;
            while (i < size)
            {
                byte b = bytes[i];
                int width = (b >= 0x81 && b <= 0x9f) || (b >= 0xe0 && b <= 0xfc) ? 2 : 1;
                if (i + width > size)
                    return motionNames.Contains(Windows932.GetString(bytes, 0, i));
                i += width;
            }
            return false;
        }

        private static void Append(IPXPmx all, IPXPmx copy, bool[] local, string label)
        {
            // The first trial retains the source skeleton order; later trials map
            // each driver to the original slot and append their private subtree.
            var replacement = new Dictionary<IPXBone, IPXBone>();
            var frame = PmxRef.Builder.Node();
            frame.Name = label;
            for (int i = 0; i < local.Length; i++)
            {
                var b = copy.Bone[i];
                if (!local[i]) replacement.Add(b, all.Bone[i]);
                else
                {
                    all.Bone.Add(b);
                    frame.Items.Add(PmxRef.Builder.BoneNodeItem(b));
                }
            }
            all.Node.Add(frame);
            Func<IPXBone, IPXBone> mapped = b =>
            {
                IPXBone shared;
                return b != null && replacement.TryGetValue(b, out shared) ? shared : b;
            };
            for (int i = 0; i < local.Length; i++)
            {
                if (!local[i]) continue;
                var b = copy.Bone[i];
                b.Parent = mapped(b.Parent);
                if (b.ToBone != null) b.ToBone = mapped(b.ToBone);
            }
            foreach (var b in copy.Body) { b.Bone = mapped(b.Bone); all.Body.Add(b); }
            foreach (var j in copy.Joint) all.Joint.Add(j);
            foreach (var v in copy.Vertex)
            {
                v.Bone1 = mapped(v.Bone1);
                v.Bone2 = mapped(v.Bone2);
                v.Bone3 = mapped(v.Bone3);
                v.Bone4 = mapped(v.Bone4);
                all.Vertex.Add(v);
            }
            for (int i = 0; i < copy.Material.Count; i++)
                foreach (var face in copy.Material[i].Faces)
                    all.Material[i].Faces.Add(face);
        }

        // Only group pairs for bodies present in this batch matter. Retaining
        // the real masks also preserves PE's interactions with its world floor.
        private sealed class CollisionGroups
        {
            private readonly bool[,] any = new bool[16,16];
            private readonly bool[,] moving = new bool[16,16];

            public void Include(IEnumerable<IPXBody> bodies, string label)
            {
                foreach (var b in bodies)
                {
                    if (b.PassGroup == null || b.PassGroup.Length != 16 || b.Group < 0 || b.Group >= 16)
                        throw Unsupported("invalid collision groups in " + label);
                    for (int other = 0; other < 16; other++)
                    {
                        if (b.PassGroup[other]) continue;
                        any[b.Group,other] = true;
                        if (b.Mode != BodyMode.Static) moving[b.Group,other] = true;
                    }
                }
                for (int g = 0; g < 16; g++)
                    for (int h = 0; h < 16; h++)
                        if (moving[g,h] && any[h,g])
                            throw Unsupported("collision filters admit contact between occupied groups "
                                + g + " and " + h + " in or across cases through " + label);
            }
        }
    }
}
