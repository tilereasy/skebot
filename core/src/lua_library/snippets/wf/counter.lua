-- tags: wf, counter, increment, pattern
-- desc: Increment counter variable in wf.vars

local function counter(key, reset)
    if not wf or not wf.vars then
        return nil
    end
    
    if reset then
        wf.vars[key] = 0
        return 0
    end
    
    local current = wf.vars[key]
    if type(current) ~= "number" then
        current = 0
    end
    
    current = current + 1
    wf.vars[key] = current
    return current
end

return counter
