-- tags: validate, type, check, assert
-- desc: Validate value matches expected type, returns ok + error message

local function check_type(value, expected, name)
    name = name or "value"
    local actual = type(value)
    if actual ~= expected then
        return false, string.format(
            "%s: expected %s, got %s", name, expected, actual
        )
    end
    return true, nil
end

return check_type
