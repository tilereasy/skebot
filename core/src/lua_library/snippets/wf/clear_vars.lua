-- tags: wf, vars, clear, reset, pattern
-- desc: Clear (set to nil) specified variables in wf.vars

local function clear_vars(var_list)
    if not wf or not wf.vars or not var_list then
        return 0
    end
    local cleared = 0
    for _, key in ipairs(var_list) do
        if wf.vars[key] ~= nil then
            wf.vars[key] = nil
            cleared = cleared + 1
        end
    end
    return cleared
end

return clear_vars
