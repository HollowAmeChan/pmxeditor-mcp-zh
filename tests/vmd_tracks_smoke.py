"""Check VMD bone key queries with a temporary, synthetic motion and no loaded model."""
import json
import struct
import tempfile
from pathlib import Path

import mcp_client as pmx


def query(name, **args):
    text, response = pmx.call(name, args)
    if response.get("isError"):
        raise RuntimeError(text)
    return json.loads(text)


def sample_motion():
    keys = [
        ("左腕", 8, (1.25, -2.5, 3.75), (0, 0.5, 0, -0.75)),
        ("tail", 3, (-1, 2, 0), (0, 0, 0, 1)),
        ("左腕", 0, (0, 0, 0), (0, 0, 0, 1)),
        ("左腕", 8, (4, 5, 6), (0, -0.5, 0, 0.75)),
    ]
    header = struct.pack("<30s20sI", b"Vocaloid Motion Data 0002", "モデル".encode("cp932"), len(keys))
    records = [struct.pack("<15sI3f4f64x", name.encode("cp932"), frame, *move, *rot)
               for name, frame, move, rot in keys]
    return header + b"".join(records) + bytes(5 * 4)


def verify(folder):
    path = folder / "fixture.vmd"
    path.write_bytes(sample_motion())
    source = {"path": str(path)}
    tracks = query("list_vmd_bone_tracks", **source, limit=1)
    assert tracks["model_name"] == "モデル" and tracks["bone_key_count"] == 4
    assert tracks["track_count"] == 2 and tracks["tracks"][0]["bone"] == "tail"
    tracks = query("list_vmd_bone_tracks", **source, cursor=tracks["next_cursor"])
    assert tracks["tracks"] == [{"bone": "左腕", "key_count": 3, "first_frame": 0, "last_frame": 8}]
    assert tracks["next_cursor"] is None

    selection = dict(source, bones=["左腕"], frames=[4, 8], limit=1)
    first = query("read_vmd_bone_keys", **selection)
    assert first["sample_kind"] == "stored_key" and first["coordinate_space"] == "vmd_bone_local"
    assert first["keys"] == [{"record_index": 0, "bone": "左腕", "frame": 8,
                              "translation": [1.25, -2.5, 3.75], "rotation_xyzw": [0, 0.5, 0, -0.75]}]
    second = query("read_vmd_bone_keys", **selection, cursor=first["next_cursor"])
    assert second["keys"][0]["record_index"] == 3 and second["keys"][0]["rotation_xyzw"] == [0, -0.5, 0, 0.75]
    assert second["next_cursor"] is None
    assert query("read_vmd_bone_keys", **source, frames=[4])["keys"] == []
    assert query("read_vmd_bone_keys", **source, bones=["missing"])["keys"] == []
    bad = folder / "truncated.vmd"
    bad.write_bytes(sample_motion()[:100])
    _, response = pmx.call("read_vmd_bone_keys", {"path": str(bad)})
    assert response.get("isError"), "Truncated bone key table was accepted"


if __name__ == "__main__":
    pmx.start()
    with tempfile.TemporaryDirectory() as directory:
        verify(Path(directory))
    print("Verified VMD tracks, local keys, duplicates, missing frames and truncated input.")
