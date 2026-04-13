-- tags: utils, log, error, console, fallback
-- desc: Log error to console and return default value

local function log_error(err_msg, default)
    if err_msg then
        -- Try to log to console if available
        if print then
            print("[ERROR] " .. tostring(err_msg))
        end
    end
    return default
end

return log_error
