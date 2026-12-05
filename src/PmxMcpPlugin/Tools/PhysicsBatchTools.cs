using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using PEPlugin.Pmx;

namespace PmxMcp
{
    internal static class PhysicsBatchTools
    {
        private static readonly string[] BodyFields = {
            "index", "mass", "position_damping", "rotation_damping", "restitution", "friction",
            "position", "rotation", "size", "group", "pass_group"
        };
        private static readonly string[] JointFields = {
            "index", "position", "rotation", "move_low", "move_high", "angle_low",
            "angle_high", "spring_move", "spring_rotate"
        };

        public static void Register(ToolRegistry registry, Editor editor)
        {
            var properties = Json.Obj(
                "bodies", RowsSchema(registry.Find("set_body"), BodyFields),
                "joints", RowsSchema(registry.Find("set_joint"), JointFields));
            var schema = Schema.Object(properties);
            schema["additionalProperties"] = false;
            registry.Add("set_physics_batch", "按索引在同一个模型快照内修改多颗刚体和多条 Joint，全部成功后提交一次。角度用弧度。",
                schema, false, args =>
                {
                    CheckFields(args);
                    return editor.Edit<object>((model, change) => Apply(model, args));
                });
        }

        internal static void CheckFields(Dictionary<string, object> args)
        {
            foreach (string field in args.Keys)
                if (field != "bodies" && field != "joints") throw new McpToolException("Unknown batch field: " + field);
        }

        // Changes only the supplied snapshot, which may belong to an isolated preview case.
        internal static object Apply(IPXPmx model, Dictionary<string, object> args)
        {
            int[] bodies = ApplyRows(args, "bodies", BodyFields, model.Body.Count,
                (i, row) => PhysicsTools.ApplyBody(model, model.Body[i], row));
            int[] joints = ApplyRows(args, "joints", JointFields, model.Joint.Count,
                (i, row) => PhysicsTools.ApplyJoint(model, model.Joint[i], row));
            if (bodies.Length + joints.Length == 0)
                throw new McpToolException("Supply at least one body or joint edit.");
            return Json.Obj("body_indices", bodies, "joint_indices", joints);
        }

        private static object RowsSchema(ToolDefinition single, string[] fields)
        {
            var existing = Json.Sub(single.InputSchema, "properties");
            var properties = fields.ToDictionary(key => key, key => existing[key]);
            var item = Schema.Object(properties, "index");
            item["additionalProperties"] = false;
            item["minProperties"] = 2;
            return Json.Obj("type", "array", "items", item);
        }

        private static int[] ApplyRows(Dictionary<string, object> args, string key, string[] fields,
            int count, Action<int, Dictionary<string, object>> apply)
        {
            if (!args.ContainsKey(key)) return new int[0];
            var rows = Json.Arr(args, key);
            if (rows == null || args[key] is Dictionary<string, object>)
                throw new McpToolException(key + " must be an array.");
            var indices = new List<int>();
            var seen = new HashSet<int>();
            foreach (var entry in rows)
            {
                var row = entry as Dictionary<string, object>;
                if (row == null || !row.ContainsKey("index") || row.Count < 2)
                    throw new McpToolException(key + " entries need an index and at least one field.");
                int index = Integer(row["index"], "index", count);
                if (!seen.Add(index)) throw new McpToolException("Duplicate " + key + " index: " + index);
                foreach (var field in row)
                {
                    if (!fields.Contains(field.Key)) throw new McpToolException("Unknown " + key + " field: " + field.Key);
                    if (field.Key != "index") Validate(row, field.Key);
                }
                apply(index, row);
                indices.Add(index);
            }
            return indices.ToArray();
        }

        private static double Number(object value, string key)
        {
            if (!(value is int || value is long || value is float || value is double || value is decimal))
                throw new McpToolException(key + " must contain JSON numbers.");
            double x = Convert.ToDouble(value, CultureInfo.InvariantCulture);
            if (double.IsNaN(x) || Math.Abs(x) > float.MaxValue)
                throw new McpToolException(key + " must fit a finite PMX float.");
            return x;
        }

        private static int Integer(object value, string key, int upperExclusive)
        {
            double x = Number(value, key);
            if (x < 0 || x >= upperExclusive || x != Math.Floor(x))
                throw new McpToolException(key + " is out of range or not an integer.");
            return (int)x;
        }

        private static void Validate(Dictionary<string, object> row, string key)
        {
            switch (key)
            {
                case "group":
                    Integer(row[key], key, 16);
                    return;
                case "mass":
                case "position_damping":
                case "rotation_damping":
                case "restitution":
                case "friction":
                    Number(row[key], key);
                    return;
                case "pass_group":
                    var flags = Json.Arr(row, key);
                    if (flags == null || flags.Length != 16 || flags.Any(value => !(value is bool)))
                        throw new McpToolException("pass_group needs exactly 16 booleans.");
                    return;
                default:
                    var vector = Json.Arr(row, key);
                    if (vector == null || vector.Length != 3)
                        throw new McpToolException(key + " needs exactly three numbers.");
                    foreach (var value in vector) Number(value, key);
                    return;
            }
        }
    }
}
