# Classic Loop Tools

Brings back the classic LoopTools menu and sidebar panel, using the loop tools that are built into Blender 5.2 and later.

Blender 5.2 and 5.3 added their own versions of the LoopTools tools, under new names in Mesh > Transform. This add-on puts them back in one place, under the names you know. Each button runs Blender's own tool.

This is an independent project. It isn't affiliated with the original [LoopTools](https://extensions.blender.org/add-ons/looptools/) and contains none of its code.

![panels](docs/panels.png)

## Install

You need Blender 5.2 or later. Blender 5.2 LTS has five of the eight tools, and 5.3 has them all:

| | 5.2 LTS | 5.3 and later |
| --- | --- | --- |
| Bridge, Circle, Flatten, Loft, Space | Yes | Yes |
| Curve, Gstretch, Relax | No | Yes |

The menu and panel only show the tools your Blender has. For the other three in 5.2, you can install the original LoopTools alongside this add-on.

1. Download `classic_loop_tools-<version>.zip` from the [latest release](https://github.com/borco/blender-classic-loop-tools/releases/latest). Don't unzip it.
2. In Blender, go to Preferences > Get Extensions, open the menu at the top right, choose Install from Disk and pick the zip.

## Use

In Edit Mode, either:

- right-click and open **Classic Loop Tools**, or
- press N and open **Edit > Classic Loop Tools**. The arrow beside each tool opens its settings.

The menu uses the settings from the panel. After running a tool, you can adjust the result in the Redo panel (F9). That doesn't change the panel's settings. Settings go back to their defaults when Blender restarts.

| Button | Blender's own tool |
| --- | --- |
| Bridge | Bridge Edge Loops, in pairs |
| Circle | To Circle |
| Curve | Curve Edge Loops Between Selected |
| Flatten | Flatten |
| Gstretch | Fit Edge Loops To Annotation |
| Loft | Bridge Edge Loops, through all the loops in turn |
| Relax | Relax Edge Loops |
| Space | Space Edge Loops Evenly |

**Parallel**, in Relax and Space, also changes the loops parallel to the ones you selected. It finds them by crossing quads, so it stops at triangles, n-gons and hidden faces.

## Compare with the original LoopTools

You can install both. Each has its own menu, panel and settings. In the right-click menu, Classic Loop Tools comes first. If you enable the original while Blender is running, that takes effect after a restart.

1. Select a loop and run a tool from the **LoopTools** menu.
2. Undo with Ctrl+Z, then run the same tool from **Classic Loop Tools**.

Use matching settings in both panels. Parallel here is Input: Parallel (all) there, Factor is Influence (1.0 is 100%), and Cuts is one less than Segments.

## Differences from LoopTools

- Results can differ slightly, because Blender's tools work a little differently.
- Gstretch follows annotations only, not Grease Pencil objects, and can't turn a stroke into new vertices.
- Bridge and Loft have no minimum width, remove faces or reverse options.

## Development

You need GNU make, [uv](https://docs.astral.sh/uv/) and Blender. uv only runs ruff, which checks the code. The tests run in Blender's own Python. On Windows, make also needs the Unix tools that come with Git.

```sh
make check     # check style, type hints and docstrings
make format    # fix what ruff can fix by itself
make test      # run the headless tests
make validate  # check the manifest
make build     # check the manifest and build dist/classic_loop_tools-<version>.zip
make           # check, test and build
make clean     # delete dist/
```

To test with another Blender version, add its path: `make test BLENDER=C:/path/to/blender.exe`.

If `blender` isn't on your PATH, create a file called `local.mk` with its path. Git ignores it.

```make
BLENDER = C:/path/to/blender.exe
```

The code follows [Blender's Python style guide](https://developer.blender.org/docs/handbook/guidelines/python/), which is PEP 8 with a few changes. Names that are only used inside the add-on start with one underscore, except for classes registered with Blender. We also require type hints and docstrings.

The test also compares every setting with Blender's own tools, so it fails if a new Blender version renames or removes one.

### Making a release

1. Set the new `version` in `classic_loop_tools/blender_manifest.toml`, commit it and push `main`.
2. Tag that commit and push the tag:

   ```sh
   git tag v1.2.0
   git push origin v1.2.0
   ```

GitHub then runs the checks, tests the add-on with the latest Blender 5.2 LTS and 5.3, builds the zip with 5.2 LTS, and publishes the release. It stops if the tag doesn't match the manifest or isn't on `main`. The release notes list the commits since the previous release, and can be edited afterwards.

To try all of this without publishing, run the Release workflow by hand from the Actions tab.

## License

[GPL-3.0-or-later](LICENSE)
