-- tags: utils, pcall, error, safe, wrapper
-- desc: Execute function with pcall, return value or nil on error

local function pcall_wrapper(fn, ...)
    if type(fn) ~= "function" then
        return nil, "not a function"
    end
    local ok, result = pcall(fn, ...)
    if ok then
        return result, nil
    else
        return nil, result
    end
end

return pcall_wrapper
