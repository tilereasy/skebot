-- tags: table, array, check, type
-- desc: Check if value is an array (sequential integer keys)

local function is_array(val)
    if type(val) ~= "table" then
        return false
    end
    local count = 0
    for k, _ in pairs(val) do
        if type(k) ~= "number" or k <= 0 or k ~= math.floor(k) then
            return false
        end
        count = count + 1
    end
    return count == #val
end

return is_array
