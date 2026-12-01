-- Smoke test for homy-hmi: Luau runs, and a WGSL shader draws through the GPU API.
type Glow = {
    context: Context,
    canvas: GPUCanvas?,
    pipeline: GPUPipeline?,
    sampler: ImageSampler,
    size: Vector,
    t: number,
}

function init(self: Glow, context: Context): boolean
    local shader = context:shader('glow')
    if shader == nil then
        print('glow: shader missing')
        return true
    end
    self.pipeline = GPUPipeline.new({
        vertex = shader,
        vertexLayout = {},
        colorTargets = { { format = 'rgba8unorm' } },
    })
    print('glow: pipeline ready')
    return true
end

function resize(self: Glow, size: Vector, scale: number)
    self.size = size
    self.canvas = self.context:gpuCanvas({ width = size.x * scale, height = size.y * scale })
end

function advance(self: Glow, seconds: number): boolean
    self.t += seconds
    return true
end

function draw(self: Glow, renderer: Renderer)
    local canvas, pipeline = self.canvas, self.pipeline
    if canvas == nil or pipeline == nil or canvas.width <= 0 then
        return
    end
    local pass = canvas:beginRenderPass({
        color = { { loadOp = 'clear', storeOp = 'store', clearValue = { r = 0, g = 0, b = 0, a = 0 } } },
    })
    pass:setPipeline(pipeline)
    pass:draw(3)
    pass:finish()
    renderer:drawImage(canvas.image, self.sampler, 'srcOver', 0.6 + 0.4 * math.sin(self.t * 2))
end

return function(context: Context): Layout<Glow>
    return {
        context = context,
        canvas = nil,
        pipeline = nil,
        sampler = ImageSampler('clamp', 'clamp', 'bilinear'),
        size = Vector.xy(0, 0),
        t = 0,
        init = init, resize = resize, advance = advance, draw = draw,
    }
end
