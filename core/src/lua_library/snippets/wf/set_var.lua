-- tags: wf, vars, set, write, mws
-- desc: Write value to wf.vars by key

local function set_var(key, value)
    if not wf or not wf.vars then
        return false
    end
    wf.vars[key] = value
    return true
end

return set_var
