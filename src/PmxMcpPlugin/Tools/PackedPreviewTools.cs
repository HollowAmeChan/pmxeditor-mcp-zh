using System;
using System.Collections.Generic;
using System.IO;
using PEPlugin.Pmd;

namespace PmxMcp
{
    internal static class PackedPreviewTools
    {
        internal sealed class Tracks
        {
            public Dictionary<string, object> ByCase;
            public HashSet<string> Required;

            public void CheckExport(string path)
            {
                var actual = VmdTrackTools.BoneTrackNames(path);
                foreach (string name in Required)
                    if (!actual.Contains(name))
                        throw new InvalidDataException("Native Fix omitted a requested dynamic bone: " + name);
            }
        }

        public static void Register(ToolRegistry registry, Editor editor)
        {
            var patch = registry.Find("set_physics_batch").InputSchema;
            var row = Schema.Object(Json.Obj("name", Schema.Str("唯一的试验名称，可使用中文"),
                "parameters", Json.Obj("anyOf", new object[] {patch, Json.Obj("type", "null")})), "name");
            row["additionalProperties"] = false;
            var schema = Schema.Object(Json.Obj(
                "model", Schema.Str("无碰撞骨链模板 PMX 的绝对路径"),
                "motion", Schema.Str("所有试验共同使用的 VMD 0002 路径"),
                "path", Schema.Str("新建的结果 VMD 绝对路径"),
                "cases", Json.Obj("type", "array", "items", row, "minItems", 1)),
                "model", "motion", "path", "cases");
            schema["additionalProperties"] = false;
            registry.Add("preview_bake_cases", "将同一模板、同一动作的各组刚体和 Joint 参数合并到一个原生 Fix 中。"
                + "输出 tracks 以试验名、原骨名索引烘焙骨名。用 preview_export_fix(job_id) 查询进度。",
                schema, false, args =>
                {
                    editor.RequireWrite();
                    editor.RequireFileAccess();
                    foreach (string key in args.Keys)
                        if (key != "model" && key != "motion" && key != "path" && key != "cases")
                            throw new McpToolException("Unknown batch argument: " + key);
                    string model = InputPath(args, "model", ".pmx");
                    string motion = InputPath(args, "motion", ".vmd");
                    var cases = Cases(args);
                    return PreviewFixTools.Start(editor, Json.Raw(args, "path") as string, delegate
                    {
                        var template = PmxRef.Builder.Pmx();
                        template.FromFile(model);
                        Dictionary<string, object> byCase;
                        var driving = VmdTrackTools.BoneTrackNames(motion);
                        var packed = PhysicsCasePacking.Build(template, driving, cases, out byCase);
                        var required = new HashSet<string>(StringComparer.Ordinal);
                        foreach (var body in packed.Body)
                            if (body.Mode != BodyMode.Static && body.Bone != null)
                                required.Add(body.Bone.Name);
                        editor.LoadPreviewMotion(packed, motion);
                        return new Tracks { ByCase = byCase, Required = required };
                    });
                });
        }

        private static string InputPath(Dictionary<string, object> args, string key, string extension)
        {
            var path = Json.Raw(args, key) as string;
            if (string.IsNullOrWhiteSpace(path) || (Path.GetPathRoot(path) ?? "").Length < 3 ||
                !string.Equals(Path.GetExtension(path), extension, StringComparison.OrdinalIgnoreCase) ||
                !File.Exists(path))
                throw new McpToolException(key + " must be an existing absolute " + extension + " path.");
            return Path.GetFullPath(path);
        }

        private static List<Dictionary<string, object>> Cases(Dictionary<string, object> args)
        {
            object[] rows = Json.Arr(args, "cases");
            if (rows == null || rows.Length == 0 || args["cases"] is Dictionary<string, object>)
                throw new McpToolException("cases must be a nonempty array.");
            var names = new HashSet<string>(StringComparer.Ordinal);
            var cases = new List<Dictionary<string, object>>();
            foreach (object value in rows)
            {
                var row = value as Dictionary<string, object>;
                if (row == null) throw new McpToolException("Each case must be an object.");
                string name = Json.Raw(row, "name") as string;
                if (string.IsNullOrWhiteSpace(name) || !names.Add(name))
                    throw new McpToolException("Each case must have a unique, nonempty string name.");
                foreach (string field in row.Keys)
                    if (field != "name" && field != "parameters")
                        throw new McpToolException("Unknown case field: " + field);
                object patch = Json.Raw(row, "parameters");
                if (patch != null && !(patch is Dictionary<string, object>))
                    throw new McpToolException("Case parameters must be an object or null.");
                cases.Add(row);
            }
            return cases;
        }
    }
}
