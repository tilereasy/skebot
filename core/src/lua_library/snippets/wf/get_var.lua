-- tags: wf, vars, get, default, mws
-- desc: Read variable from wf.vars with default value fallback

local function get_var(key, default)
    if not wf or not wf.vars then
        return default
    end
    local val = wf.vars[key]
    if val == nil or val == "" then
        return default
    end
    return val
end

return get_var
