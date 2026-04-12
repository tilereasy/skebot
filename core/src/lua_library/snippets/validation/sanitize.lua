-- tags: validate, sanitize, clean, defaults
-- desc: Fill missing fields with defaults and strip unknown keys

local function sanitize(data, schema_defaults)
    local result = {}
    for key, default in pairs(schema_defaults) do
        if data[key] ~= nil then
            result[key] = data[key]
        else
            result[key] = default
        end
    end
    return result
end

return sanitize