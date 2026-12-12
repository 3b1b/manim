[![pypi version](https://img.shields.io/pypi/v/manimgl?logo=pypi)](https://pypi.org/project/manimgl/)
[![MIT License](https://img.shields.io/badge/license-MIT-blue.svg?style=flat)](http://choosealicense.com/licenses/mit/)
[![Manim Subreddit](https://img.shields.io/reddit/subreddit-subscribers/manim.svg?color=ff4301&label=reddit&logo=reddit)](https://www.reddit.com/r/manim/)
[![Manim Discord](https://img.shields.io/discord/581738731934056449.svg?label=discord&logo=discord)](https://discord.com/invite/bYCyhM9Kz2)
[![docs](https://github.com/3b1b/manim/workflows/docs/badge.svg)](https://3b1b.github.io/manim/)

# Phanim
Phanim is a fork of Manim with a few changes to make cooler physics animations (hence the name).
Features over Manim:
- Timeline
- Hot reloading on file save
- Audio synced to timeline for easy voiceover synchronization `self.add_sound("sound.wav")`
- Skybox object (for cool visuals like a space skybox) `self.add(Skybox("skybox.png"))`
- Bloom (looks nice) `self.add_bloom(intensity=3.0, threshold=0.52, radius=5.0)`
- Zones
- Upgraded library requirements to fix ManimGL's requirement of "setuptools<81" among others

## Zones
What are zones? 
They are named regions of space where you can put stuff, and easily go back and forth between them
Inspired by Bobbybroccoli videos, where he does the entire explaination in a single scene and moves around different zones for different explainations.
This is made as a way to achieve that result programatically without manual camera animation.

You make a zone
```py
zone1 = self.new_zone("zone1") # This creates a new zone and moves to it
zone1.play(ShowCreation(Text("test")))
# You can even give it a direction on how to face the zone
zone2 = self.new_zone("zone2",camera_direction=OUT) # makes a new zone that is automatically placed next to the previous one, and makes the camera face it
zone1.play(ShowCreation(Text("test2")))
self.go_to_zone("zone1")
```



## Using phanim
Try running the following:
```sh
manimgl example_scenes.py OpeningManimExample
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
