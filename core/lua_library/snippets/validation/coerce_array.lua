-- tags: validate, coerce, array, wrap
-- desc: Coerce value to array (wrap if not array)

local function coerce_array(val)
    if val == nil then
        return {}
    end
    if type(val) ~= "table" then
        return {val}
    end
    -- Check if it's already an array (sequential integer keys)
    local max_idx = 0
    for k, _ in pairs(val) do
        if type(k) == "number" and k > 0 then
            max_idx = math.max(max_idx, k)
        end
    end
    if max_idx == #val then
        return val
    end
    return {val}
end

return coerce_array
