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

## Small additions

[ ] ImplicitSurface mobject (marching cubes on f(x, y, z) = 0, cached and animated). Gives math visuals like isosurfaces, torus knots and level sets in 3D. Pure math, no new dependency (numpy is there). Size M.
[ ] Camera keyframe track for the timeline: self.camera_keyframe(2.0, phi=..., theta=...) with smooth interpolation. You said the timeline and lighting are the riskiest parts, so a feature built directly on the timeline is a strong, in-scope idea. Size M.

## ToDo
[ ] Double check performance of the new FieldLines