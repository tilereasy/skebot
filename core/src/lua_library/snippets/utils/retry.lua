-- tags: utils, retry, attempt, error, resilience
-- desc: Retry a function up to N times on failure

local function retry(fn, max_attempts, delay_fn)
    max_attempts = max_attempts or 3
    for attempt = 1, max_attempts do
        local ok, result = pcall(fn)
        if ok then
            return result, nil
        end
        if attempt == max_attempts then
            return nil, result
        end
        if delay_fn then
            delay_fn(attempt)
        end
    end
end

return retry