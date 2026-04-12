-- tags: string, template, interpolate, format
-- desc: Simple template interpolation with {key} placeholders

local function interpolate(template, data)
    if not template or not data then
        return template or ""
    end
    return template:gsub("{(%w+)}", function(key)
        local val = data[key]
        if val == nil then
            return "{" .. key .. "}"
        end
        return tostring(val)
    end)
end

return interpolate
