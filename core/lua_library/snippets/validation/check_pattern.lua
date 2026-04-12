-- tags: validate, pattern, match, regex, string
-- desc: Validate string matches a Lua pattern

local function check_pattern(value, pattern, name)
    name = name or "value"
    if type(value) ~= "string" then
        return false, string.format("%s: expected string, got %s", name, type(value))
    end
    if not value:match(pattern) then
        return false, string.format("%s: does not match pattern '%s'", name, pattern)
    end
    return true, nil
end

return check_pattern