# Material texture tiling past the 1024-row 2-D ceiling

Seat 4 (GPU). Same pattern as transform-tex tiling (#610): one
`RGBA32F` row per instance is a tall `sampler2D` below 1024
instances, and a `sampler2DArray` past that. Layers stay inside
GL 3.3's guaranteed 1024×1024×256. 1M instances is four layers.

`--suite material-tex-tile` clocks pack / emit / MB / layers at
last-2-D (1024), first-tile (1025), and the 1M rung. Host clocks
only. Not a frame time. Not a 1M paint. Do not invent a laptop fps.

Small-scene emit is unchanged (`sampler2D`, `ivec2(texel, i)`).
