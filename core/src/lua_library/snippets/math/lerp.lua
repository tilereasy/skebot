-- tags: math, lerp, interpolate, remap, scale
-- desc: Linear interpolation and value remapping between ranges

local function lerp(a, b, t)
    return a + (b - a) * t
end

local function remap(value, in_min, in_max, out_min, out_max)
    if in_max == in_min then return out_min end
    local t = (value - in_min) / (in_max - in_min)
    return lerp(out_min, out_max, t)
end

return { lerp = lerp, remap = remap }
