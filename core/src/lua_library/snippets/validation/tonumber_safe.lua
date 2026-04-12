-- tags: validate, tonumber, safe, fallback
-- desc: Safely convert string to number with fallback

local function tonumber_safe(str, fallback)
    fallback = fallback or 0
    if str == nil then
        return fallback
    end
    local num = tonumber(str)
    if num == nil then
        return fallback
    end
    return num
end

return tonumber_safe
