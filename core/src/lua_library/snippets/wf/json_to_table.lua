-- tags: wf, vars, json, parse, table
-- desc: Parse JSON string from wf.vars into Lua table

local function json_to_table(key, default)
    default = default or {}
    if not wf or not wf.vars then
        return default
    end
    local json_str = wf.vars[key]
    if not json_str or type(json_str) ~= "string" then
        return default
    end
    
    -- Simple JSON parsing for flat objects
    local result = {}
    -- Parse {"key":"value",...} format
    for k, v in json_str:gmatch('"([^"]+)":"([^"]+)"') do
        result[k] = v
    end
    -- Parse {"key":123,...} numeric values
    for k, v in json_str:gmatch('"([^"]+)":(%-?%d+%.?%d*)') do
        result[k] = tonumber(v)
    end
    -- Parse boolean values
    for k in json_str:gmatch('"([^"]+)":true') do
        result[k] = true
    end
    for k in json_str:gmatch('"([^"]+)":false') do
        result[k] = false
    end
    
    return result
end

return json_to_table
