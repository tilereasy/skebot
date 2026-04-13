-- tags: validate, number, range, bounds, clamp
-- desc: Check if number is within min/max range, optional clamp

local function in_range(value, min_val, max_val)
    if type(value) ~= "number" then
        return false, "not a number"
    end
    if value < min_val then
        return false, string.format("%s < min(%s)", value, min_val)
    end
    if value > max_val then
        return false, string.format("%s > max(%s)", value, max_val)
    end
    return true, nil
end

local function clamp(value, min_val, max_val)
    if type(value) ~= "number" then return min_val end
    if value < min_val then return min_val end
    if value > max_val then return max_val end
    return value
end

return { in_range = in_range, clamp = clamp }
