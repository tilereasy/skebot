-- tags: validate, nil, default, fallback
-- desc: Return default if value is nil or empty string

local function default_if_nil(val, default)
    if val == nil or val == "" then
        return default
    end
    return val
end

return default_if_nil
