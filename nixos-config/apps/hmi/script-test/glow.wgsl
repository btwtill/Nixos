// A soft round glow from a full-screen triangle (no vertex buffer).
struct VOut { @builtin(position) pos: vec4<f32>, @location(0) uv: vec2<f32> };

@vertex fn vs_main(@builtin(vertex_index) i: u32) -> VOut {
  let p = vec2<f32>(f32((i << 1u) & 2u), f32(i & 2u));
  var o: VOut;
  o.pos = vec4<f32>(p * 2.0 - 1.0, 0.0, 1.0);
  o.uv = p;
  return o;
}

@fragment fn fs_main(v: VOut) -> @location(0) vec4<f32> {
  let d = length(v.uv - vec2<f32>(0.5, 0.5)) * 2.0;
  let a = smoothstep(1.0, 0.0, d);
  return vec4<f32>(1.0 * a, 0.55 * a, 0.1 * a, a);   // premultiplied orange
}
