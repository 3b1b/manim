![style showcase](https://raw.githubusercontent.com/jxqu3/phanim/master/logo/phanimlogo.png)

# Phanim
Phanim is a fork of Grant Sanderson's Manim with a few changes to make cooler physics animations (hence the name).
Sine features over Manim:
- Timeline
- Hot reloading on file save
- Audio synced to timeline for easy voiceover synchronization `self.add_sound("sound.wav")`
- Skybox object (for cool visuals like a space skybox) `self.add(Skybox("skybox.png"))`
- Procedural Skybox object for custom shaders `self.add(SpaceSkybox() # example procedural space skybox`
- Procedural planets, stars and celestial bodies (useful for astrophysics animations)
- Quickly make shaders for objects (fragment and vertex!)
- Post processing effects
- Bloom (looks nice) `self.add_bloom(intensity=3.0, threshold=0.52, radius=5.0)`
- Zones and subzones system (easy animation of multiple concepts in one single scene)
- Styles and themes for objects 
- Upgraded library requirements to fix ManimGL's requirement of "setuptools<81" among others
- Convenience functions like automatically making the camera face an object
- Typst support (ManimCE has it but ManimGL does not)
- Support for Implicit surfaces
- Camera keyframes for cinematic background movement
- Ability to play animations in the background without waiting for them to finish
- Slides! Integrated with scenes for easy animation of slides!
- Field Lines

More technical info on all that in [USAGE.md](https://github.com/jxqu3/phanim/blob/master/USAGE.md)

## Zones
What are zones? 
They are named regions of space where you can put stuff, and easily go back and forth between them
Inspired by Bobbybroccoli videos, where he does the entire explaination in a single scene and moves around different zones for different explainations.
This is made as a way to achieve that result programatically without manual camera animation.

You make a zone
```py
zone1 = self.add_zone("zone1") # This creates a new zone and moves to it
zone1.play(ShowCreation(Text("test")))
# You can even give it a direction on how to face the zone
zone2 = self.add_zone("zone2",camera_direction=UP+OUT) # makes a new zone that is automatically placed next to the previous one, and makes the camera face it
# Camera direction lets you say from what angle to look at the zone (default is straight from UP)
zone1.play(ShowCreation(Text("test2")))
self.go_to_zone("zone1") # And you go back to the first one to explain it further

# You can even add smaller subzones inside of the zones to explain parts of concepts that automatically scale objects added to them
subzone = zone1.add_subzone(scale=2, offset=LEFT) # Camera will do a 2x zoom by getting physically closer to the zone, and will go 1 unit to the left
subzone.play(DrawBorderAndThenFill("subzone"))
```
More info in USAGE.md.

## Styles and Themes
Phanim implements a Style and Theme system that gives custom looks to VMObjects (style) or full scenes (theme) for more originality.
For example, a `ColoredPencilStyle` can be applied to a VMObject to give it a nice hand-drawn look.
A `CartoonStyle` can be applied for a thick background outline to any VMObject, and so on.
![style showcase](https://raw.githubusercontent.com/jxqu3/phanim/master/logo/styleshowcase.png)

These styles can modify the fill and stroke vector paths of objects, and even apply **custom shaders** to them.
![shader showcase](https://raw.githubusercontent.com/jxqu3/phanim/master/logo/watershader.png)

## Should I use this? Are you going to maintain this?
I have just started with this and have no idea how much I will use it nor whether or not I will keep developing this fork. You should not use this expecting any updates or any form of guarantee your code will work. This is also very much unstable (specially the timeline seeking often leads to glitches). I published this repository in the case someone can find any use to it, but I reserve the right to just not touch the repo again if I don't have the time or don't feel like it.

## Installing
Phanim needs Python 3.12 or newer.
```sh
pip install phanimgl
```
This gives you two commands: `phanim` and `phanim-render`.

The package is an alpha, so add `--pre` if you have already installed a stable release:
```sh
pip install --pre phanimgl
```

Typst objects need one more package. Install the `typst` extra:
```sh
pip install "phanimgl[typst]"
```

## On AI
Most modifications on this fork have been written by AI. My main input has been asking for features, making the example scenes, and having a mild understanding of how Manim and graphics works. I didn't write that much code. I'm generally against vibe coding because it produces bad code that you don't understand. However, unlike most of my projects that I do for fun and therefore code them myself, I made this project out of the necessity to achieve the kind of visuals I'd like for my videos without losing as much time, because I'm busy studying and I don't have much free time. The style I aim for is not possible or reasonable in stock Manim, and I instead use blender, which has a slow workflow for algebraic deductions animations and for animating objects appearing and disappearing. For that reason, spending much time developing this would defeat its whole purpose of saving me time, and so this is mostly vibecoded over the ManimGL repo, albeit with revisions on changes and testing the results on hand-made scenes.

## Using phanim
Try running the following:
```sh
phanim example_scenes.py OpeningManimExample
```
This should pop up a window playing a simple scene.

Look through the [example scenes](https://3b1b.github.io/manim/getting_started/example_scenes.html) to see examples of the library's syntax, animation types and object types. In the [3b1b/videos](https://github.com/3b1b/videos) repo, you can see all the code for 3blue1brown videos, though code from older videos may not be compatible with the most recent version of manim. The readme of that repo also outlines some details for how to set up a more interactive workflow, as shown in [this manim demo video](https://www.youtube.com/watch?v=rbu7Zu5X1zI) for example.

When running in the CLI, some useful flags include:
* `-w` to write the scene to a file
* `-o` to write the scene to a file and open the result
* `-s` to skip to the end and just show the final frame.
    * `-so` will save the final frame to an image and show it
* `-n <number>` to skip ahead to the `n`'th animation of a scene.
* `-f` to make the playback window fullscreen

Take a look at custom_config.yml for further configuration.  To add your customization, you can either edit this file, or add another file by the same name "custom_config.yml" to whatever directory you are running manim from.  For example [this is the one](https://github.com/3b1b/videos/blob/master/custom_config.yml) for 3blue1brown videos.  There you can specify where videos should be output to, where manim should look for image files and sounds you want to read in, and other defaults regarding style and video quality.


## License
This project falls under the MIT license.
