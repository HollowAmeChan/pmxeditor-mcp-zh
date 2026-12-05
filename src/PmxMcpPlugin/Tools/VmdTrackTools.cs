using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;

namespace PmxMcp
{
    // Read the on-disk track names without binding them to the currently open PMX.
    // Fix exports may include probe bones that are absent from that model.
    internal static class VmdTrackTools
    {
        private const int RecordSize = 111;
        private static readonly Encoding Japanese = Encoding.GetEncoding(932);

        public static void Register(ToolRegistry registry, Editor editor)
        {
            var path = Schema.Str("VMD 0002 文件的绝对路径，可使用原动作或 PE Fix 导出的动作");
            var limit = Schema.Int("每页记录数，默认 256，最多 2048");
            registry.Add("list_vmd_bone_tracks", "列出文件中实际存有关键帧的骨轨道、键数和首末帧，按骨名排序。",
                Schema.Object(Json.Obj("path", path, "limit", limit,
                    "cursor", Schema.Int("上一页返回的 next_cursor，默认从第一条轨道开始")), "path"),
                true, args => { editor.RequireFileAccess(); return Read(args, true); });
            registry.Add("read_vmd_bone_keys",
                "批量读取文件里实际存储的骨骼关键帧，按文件顺序返回。位移为 VMD 骨骼局部偏移，"
                + "旋转为原始局部四元数 XYZW。缺键帧省略，保留重复键。此接口不计算插值或世界姿势。",
                Schema.Object(Json.Obj("path", path, "limit", limit,
                    "bones", Schema.StrArray("精确匹配 VMD 内的骨骼名称，省略时读取所有骨"),
                    "frames", Schema.IntArray("只读取这些 VMD 帧号上的存储键，省略时读取所有帧"),
                    "cursor", Schema.Int("上一页返回的 next_cursor，指向文件中的骨键记录")), "path"),
                true, args => { editor.RequireFileAccess(); return Read(args, false); });
        }

        private static object Read(Dictionary<string, object> args, bool listTracks)
        {
            string path = Json.Str(args, "path", "");
            if (string.IsNullOrWhiteSpace(path) || (Path.GetPathRoot(path) ?? "").Length < 3 ||
                !string.Equals(Path.GetExtension(path), ".vmd", StringComparison.OrdinalIgnoreCase))
                throw new McpToolException("Supply an absolute .vmd file path.");
            path = Path.GetFullPath(path);
            uint cursor = UInt(Json.Raw(args, "cursor") ?? 0, "cursor");
            uint limit = UInt(Json.Raw(args, "limit") ?? 256, "limit");
            if (limit == 0 || limit > 2048) throw new McpToolException("limit must be 1 to 2048");

            using (var reader = new BinaryReader(File.OpenRead(path)))
            {
                string modelName;
                uint count = ReadHeader(reader, out modelName);
                var result = Json.Obj("path", path, "model_name", modelName, "source", "vmd_file",
                    "bone_key_count", count, "next_cursor", null);
                if (listTracks) Tracks(reader, count, cursor, limit, result);
                else Keys(reader, count, cursor, limit, args, result);
                return result;
            }
        }

        private static uint ReadHeader(BinaryReader reader, out string modelName)
        {
            if (reader.BaseStream.Length < 54 ||
                FixedString(reader.ReadBytes(30), 30, Encoding.ASCII) != "Vocaloid Motion Data 0002")
                throw new McpToolException("Expected a VMD 0002 header.");
            modelName = FixedString(reader.ReadBytes(20), 20, Japanese);
            uint count = reader.ReadUInt32();
            if ((long)count * RecordSize > reader.BaseStream.Length - reader.BaseStream.Position)
                throw new McpToolException("Truncated VMD bone key table.");
            return count;
        }

        internal static HashSet<string> BoneTrackNames(string path)
        {
            var names = new HashSet<string>(StringComparer.Ordinal);
            using (var r = new BinaryReader(File.OpenRead(path)))
            {
                string modelName;
                uint count = ReadHeader(r, out modelName);
                var record = new byte[RecordSize];
                for (uint i = 0; i < count; i++)
                {
                    ReadRecord(r, record);
                    names.Add(FixedString(record, 15, Japanese));
                }
            }
            return names;
        }

        private static string FixedString(byte[] bytes, int length, Encoding encoding)
        {
            int end = Array.IndexOf(bytes, (byte)0, 0, length);
            return encoding.GetString(bytes, 0, end < 0 ? length : end);
        }

        private static uint UInt(object value, string field)
        {
            uint parsed;
            if (value is string || !uint.TryParse(Convert.ToString(value, CultureInfo.InvariantCulture),
                NumberStyles.None, CultureInfo.InvariantCulture, out parsed))
                throw new McpToolException(field + " must be a non-negative 32-bit integer");
            return parsed;
        }

        private static void ReadRecord(BinaryReader reader, byte[] record)
        {
            int used = 0;
            while (used < record.Length)
            {
                int got = reader.Read(record, used, record.Length - used);
                if (got == 0) throw new McpToolException("Truncated VMD bone key record.");
                used += got;
            }
        }

        private sealed class Track
        {
            public uint Count;
            public uint First = uint.MaxValue;
            public uint Last;
        }

        private static void Tracks(BinaryReader reader, uint count, uint cursor, uint limit,
            Dictionary<string, object> result)
        {
            var tracks = new SortedDictionary<string, Track>(StringComparer.Ordinal);
            var record = new byte[RecordSize];
            for (uint i = 0; i < count; i++)
            {
                ReadRecord(reader, record);
                string name = FixedString(record, 15, Japanese);
                uint frame = BitConverter.ToUInt32(record, 15);
                Track track;
                if (!tracks.TryGetValue(name, out track)) tracks[name] = track = new Track();
                track.Count++;
                track.First = Math.Min(frame, track.First);
                track.Last = Math.Max(frame, track.Last);
            }
            var page = new List<object>();
            uint index = 0;
            foreach (var pair in tracks)
            {
                if (index++ < cursor) continue;
                if (page.Count == limit) { result["next_cursor"] = index - 1; break; }
                page.Add(Json.Obj("bone", pair.Key, "key_count", pair.Value.Count,
                    "first_frame", pair.Value.First, "last_frame", pair.Value.Last));
            }
            result["tracks"] = page;
            result["track_count"] = tracks.Count;
        }

        private static HashSet<T> Filter<T>(Dictionary<string, object> args, string field, Func<object, T> convert)
        {
            if (!args.ContainsKey(field)) return null;
            object[] values = Json.Arr(args, field);
            if (values == null || Json.Raw(args, field) is Dictionary<string, object>)
                throw new McpToolException(field + " must be an array");
            var filter = new HashSet<T>();
            foreach (object value in values) filter.Add(convert(value));
            return filter;
        }

        private static void Keys(BinaryReader reader, uint count, uint cursor, uint limit,
            Dictionary<string, object> args, Dictionary<string, object> result)
        {
            var bones = Filter(args, "bones", value =>
            {
                if (!(value is string)) throw new McpToolException("bones must contain strings");
                return (string)value;
            });
            var frames = Filter(args, "frames", value => UInt(value, "frames"));
            var keys = new List<object>();
            var record = new byte[RecordSize];
            reader.BaseStream.Seek((long)Math.Min(count, cursor) * RecordSize, SeekOrigin.Current);
            for (uint i = cursor; i < count; i++)
            {
                ReadRecord(reader, record);
                uint frame = BitConverter.ToUInt32(record, 15);
                if (frames != null && !frames.Contains(frame)) continue;
                string name = FixedString(record, 15, Japanese);
                if (bones != null && !bones.Contains(name)) continue;
                if (keys.Count == limit) { result["next_cursor"] = i; break; }
                keys.Add(Json.Obj("record_index", i, "bone", name, "frame", frame,
                    "translation", Vector(record, 19, 3), "rotation_xyzw", Vector(record, 31, 4)));
            }
            result["keys"] = keys;
            result["sample_kind"] = "stored_key";
            result["coordinate_space"] = "vmd_bone_local";
            result["frames_per_second"] = 30;
        }

        private static float[] Vector(byte[] record, int offset, int length)
        {
            var result = new float[length];
            for (int i = 0; i < length; i++)
            {
                float value = BitConverter.ToSingle(record, offset + 4 * i);
                if (float.IsNaN(value) || float.IsInfinity(value))
                    throw new McpToolException("Non-finite value in a requested VMD bone key.");
                result[i] = value;
            }
            return result;
        }
    }
}
