# Phanim roadmap
### What do I want this to be?
This is supposed to be a fork of manimgl with features that make it better suited for 3D physics animations.

## Deterministic Physics Layer
A deterministic easy-to-use physics layer with a simple readable API to showcase physics easily. This should be as simple as possible.
Something like this seems reasonable
```py
world = PhysicsWorld(gravity=[0, -9.8, 0], floor=Plane(z=0, restitution=0.7))

ball = Ball(radius=0.4).add_body(mass=1.0, position=UP * 4, velocity=RIGHT * 2)
spring = Spring(a=ball, b=anchor, stiffness=30, damping=0.4)
trail = TracedPath(ball.get_center)

self.add(world, ball, spring, trail)
world.simulate(4.0)      # 4 seconds of physics, deterministic
```
It should not be too complex as that would be very hard to maintain, and at that point maybe it's better to use a ready-made physics engine.

### Parts:

- Particle / body state moved by semi-implicit Euler with a fixed step (for example 1/240 s) inside an accumulator. This is the important design point: Scene.update_mobjects(dt) passes a changing dt, so a naive position += velocity * dt gives different results in the preview and in -w renders. A fixed step makes the same scene give the same motion everywhere.
- Springs, damping, gravity, plane and sphere collisions. All in 3D, so it pairs with Sphere, Surface, SpaceSkybox and the camera. Spring drawn as a real coiled mobject (should be able to be set to invisible) between two bodies, not a straight line. That is the visual payoff and the part that looks good in a 3D scene (the purpose is to make 3D physics animation easily and fast).
- Trails through the existing TracedPath. Determinism for the timeline: seedable, and either snapshot the body states per segment or re-run from t=0 on a seek. 

### Size: M-L
Would require a whole new module, but could make the library more appealing (right now it's just a slightly cooler looking manim)

## Better Input and interactivity API for easy interactive stuff Size: M
TODO: Plan this out

## Physics-based Lighting
TODO: Plan this too
This could need a big rewrite of the rendering pipeline and performance could be bad. Might need to consider a full rewrite in another language at this point? 
This would allow for cooler physics animations though

## Optics visualization MObjects
MObjects to visualize optics concepts. TODO: elaborate

## GPU-accelerated MObjects
Field lines are currently not realtime-renderable. They are too slow, and CPU is not enough for them.
A long-term goal could be implementing a way to GPU-accelerate complex MObjects like Field Lines.
This would involve a big restructure and a system to convert python expressions into wgsl shaders.

## Importing 3D models (gltf and the like)
This could need physically based rendering implemented first if we want it to look nice

## Physics and chemistry related mobjects
Including but not limited to:
- Element mobject (chemical elements)
- Bohr and quantum Atom mobjects (3D and 2D?) Procedural, inputting number of protons,neutrons and electrons
- 3D Particle mobject (mostly a vibrating sphere for visual purposes only with a sign (like - for electrons, + for positrons, and the symbol for other subatomic particles))
- Black holes, stars, and other celestial bodies

## Engine rewrite to Rust.
This change is really big and out-of-scope for now.
Experiments will be made on my free time.
This rewrite would turn only the engine into rust, keeping the python API for scene development
The advantages are mainly performance-related, as currently things such as the FieldLines are unperformant largely because of python overhead.
Switching the engine to rust would fix those problems
This rewrite would be gradual, turning specially slow functions into rust one by one, not a full rewrite in one go.

According to some rough calculations, rewrite just the field lines calculation in rust would lead to 10-30x performance boost with the same algorithms
fast mode: 21 ms → roughly 1–3 ms
accurate mode: 89 ms → roughly 5–10 ms
Achieving realtime field lines!!!

Physics based rendering would also be easier to implement with at least the more demanding parts written in Rust.

Why rust instead of any other lower level language? It's easier to integrate into the project than C++, mostly thanks to cargo being much simpler than the C/C++ ecosystem. Go is a bit too simple of a language for me and I just really like rust.

The disadvantage is that this would make the library harder to add to without forking or making a pull request. Extending by users would get harder (not impossible by any means).

A problem specific to the field lines example: this has the same issue as the GPU accelerated thing, the user gives a python function as of now. We'd need to convert that somehow to rust. (writing a simple parser for expressions would suffice)

This needs careful planning and consideration. 

## Small additions

## ToDo
