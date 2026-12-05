"""Exercise the four VMD preview commands on a running PMX Editor test instance."""
import argparse
import json
from pathlib import Path

import mcp_client as pmx


def call(name, **arguments):
    text, result = pmx.call(name, arguments)
    if result.get("isError"):
        raise RuntimeError(f"{name} failed: {text}")
    return json.loads(text)


def view_open():
    result = call("preview_status")
    if not isinstance(result.get("view_open"), bool):
        raise RuntimeError(f"preview_status returned an invalid view_open: {result}")
    return result["view_open"]


def verify(model, motions):
    pmx.start()
    required = {"preview_load_vmd", "preview_play", "preview_stop", "preview_status"}
    registered = {tool["name"] for tool in pmx.rpc("tools/list")["tools"]}
    if required - registered:
        raise RuntimeError(f"Missing preview tools: {sorted(required - registered)}")
    view_open()  # A previous preview may still be open.
    call("open_model", path=str(model))

    # The model is a file, so its putative child is guaranteed to be missing.
    for bad_path in (model, motions[0].name, model / "missing.vmd"):
        _, error = pmx.call("preview_load_vmd", {"path": str(bad_path)})
        if not error.get("isError"):
            raise RuntimeError(f"preview_load_vmd accepted an invalid path: {bad_path}")

    sequence = motions if len(motions) > 1 else motions * 2
    for motion in sequence:
        loaded = call("preview_load_vmd", path=str(motion))
        if loaded.get("motion") != str(motion) or loaded.get("view_open") is not True:
            raise RuntimeError(f"Unexpected preview_load_vmd response: {loaded}")
        try:
            playing = call("preview_play")
            if playing.get("command_sent") != "play" or not view_open():
                raise RuntimeError(f"Unexpected preview_play response: {playing}")
        finally:
            stopped = call("preview_stop")
        if stopped.get("command_sent") != "stop" or not view_open():
            raise RuntimeError(f"Unexpected preview_stop response: {stopped}")
        print(f"Verified load, play and stop commands for {motion.name}")


def main():
    parser = argparse.ArgumentParser(
        description="Open a model and test VMD preview in a running PMX Editor test instance.",
        epilog="Set PMX_MCP_PORT to use an isolated instance. The default port is 38731.",
    )
    parser.add_argument("model", type=Path, help="rigged PMX file to open in the test instance")
    parser.add_argument("motions", nargs="+", type=Path,
                        help="VMD files to preview in order; a single file is loaded twice")
    args = parser.parse_args()
    model = args.model.resolve()
    motions = [path.resolve() for path in args.motions]
    if model.suffix.lower() != ".pmx" or not model.is_file():
        parser.error(f"Expected an existing .pmx file: {model}")
    for motion in motions:
        if motion.suffix.lower() != ".vmd" or not motion.is_file():
            parser.error(f"Expected an existing .vmd file: {motion}")
    try:
        verify(model, motions)
    except (pmx.NotRunning, RuntimeError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
