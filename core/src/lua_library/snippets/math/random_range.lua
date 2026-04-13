-- tags: math, random, range, seed
-- desc: Generate random integer within min/max range

local function random_range(min_val, max_val)
    return math.random(min_val, max_val)
end

local function random_float(min_val, max_val)
    return min_val + math.random() * (max_val - min_val)
end

return { int = random_range, float = random_float }