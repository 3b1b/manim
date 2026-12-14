#!/usr/bin/env python
import os
import time
import traceback

from addict import Dict

from phanimlib import __version__
from phanimlib.config import manim_config
from phanimlib.config import parse_cli
import phanimlib.extract_scene
from phanimlib.utils.cache import clear_cache
from phanimlib.window import Window


from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from argparse import Namespace


def wait_for_source_change(window, file_name: str | None) -> bool:
    """Keep the preview window alive until the broken source is edited again."""
    if not file_name:
        return False
    source_path = os.path.abspath(os.path.expanduser(file_name))
    try:
        stat = os.stat(source_path)
        baseline = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        baseline = None

    if window is not None:
        window.scene = None
        window.canvas.set_title("Phanim — Scene error (details in terminal)")

    candidate = None
    while window is not None and not window.is_closing:
        window.poll_events()
        try:
            stat = os.stat(source_path)
            signature = (stat.st_mtime_ns, stat.st_size)
        except OSError:
            signature = None
        if signature != baseline and signature is not None:
            if signature == candidate:
                return True
            candidate = signature
        else:
            candidate = None
        time.sleep(0.1)
    return False


def is_embed_reload(err: BaseException) -> bool:
    """
    Whether this is the way an embedded IPython session asks for the scene to be loaded
    again. IPython is imported here rather than with the module, so that starting a preview
    does not load it.
    """
    try:
        from IPython.terminal.embed import KillEmbedded
    except ImportError:
        return False
    return isinstance(err, KillEmbedded)


def run_scenes():
    """
    Runs the scenes in a loop and detects when a scene reload is requested.
    """
    # Create a new dict to be able to upate without
    # altering global configuration
    scene_config = Dict(manim_config.scene)
    run_config = manim_config.run
    window = None
    run_config.reload_state = None

    while True:
        if run_config.show_in_window and (window is None or window.is_closing):
            # Keep the preview surface and GPU device across scene reloads.
            window = Window(**manim_config.window)
            scene_config.update(window=window)
        active_scene = None
        try:
            # Blocking call since a scene may init an IPython shell()
            scenes = phanimlib.extract_scene.main(scene_config, run_config)
            # Keep is_reload set while loading so ModuleLoader refreshes user imports, then
            # clear it before the newly loaded scene starts watching for another save.
            run_config.is_reload = False
            for scene in scenes:
                active_scene = scene
                scene.run()
                if run_config.is_reload:
                    break
            if run_config.is_reload:
                continue
            return
        except KeyboardInterrupt:
            break
        except Exception as err:
            # Requested via the `exit_raise` IPython runline magic
            # by means of the reload_scene() command
            if is_embed_reload(err):
                continue
            if not run_config.show_in_window:
                raise
            traceback.print_exc()
            print("Preview is waiting for a source file change before retrying.")
            if active_scene is not None:
                try:
                    active_scene.timeline.close_audio()
                except Exception:
                    pass
            if not wait_for_source_change(window, run_config.file_name):
                break
            # Rebuild imported user modules on the next attempt. reload_state is
            # deliberately retained so a successful retry can restore the playhead.
            run_config.is_reload = True


def main():
    """
    Main entry point for Phanim.
    """
    print(f"Phanim \033[32mv{__version__}\033[0m")
    print(f"Shoutout to ManimGL and its creator \033[31m@3b1b\033[0m")

    args = parse_cli()
    if args.version and args.file is None:
        return
    if args.clear_cache:
        clear_cache()

    run_scenes()


if __name__ == "__main__":
    main()
