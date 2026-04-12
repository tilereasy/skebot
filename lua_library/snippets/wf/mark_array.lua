-- tags: wf, array, mark, utils, mws
-- desc: Mark existing variable as array using _utils.array.markAsArray

local function mark_array(var_name)
    if not wf or not wf.vars or not var_name then
        return false
    end
    
    local val = wf.vars[var_name]
    if type(val) ~= "table" then
        return false
    end
    
    if _utils and _utils.array and _utils.array.markAsArray then
        _utils.array.markAsArray(val)
        return true
    end
    
    return false
end

return mark_array
