-- tags: datetime, iso, unix, timestamp, parse
-- desc: Parse ISO 8601 datetime to Unix timestamp (seconds since epoch)

local function iso_to_unix(iso_str)
    if not iso_str or type(iso_str) ~= "string" then
        return nil
    end
    -- Parse ISO format: 2023-01-15T10:30:00 or 2023-01-15T10:30:00Z
    local year, month, day, hour, min, sec = iso_str:match(
        "(%d%d%d%d)%-(%d%d)%-(%d%d)[T ](%d%d):(%d%d):(%d%d)"
    )
    if not year then
        return nil
    end
    
    -- Simple epoch calculation (days since 1970-01-01)
    year, month, day = tonumber(year), tonumber(month), tonumber(day)
    hour, min, sec = tonumber(hour), tonumber(min), tonumber(sec)
    
    local days_in_month = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31}
    local function is_leap(y)
        return (y % 4 == 0 and y % 100 ~= 0) or (y % 400 == 0)
    end
    
    local days = 0
    for y = 1970, year - 1 do
        days = days + (is_leap(y) and 366 or 365)
    end
    
    for m = 1, month - 1 do
        local dim = days_in_month[m]
        if m == 2 and is_leap(year) then
            dim = 29
        end
        days = days + dim
    end
    
    days = days + day - 1
    return days * 86400 + hour * 3600 + min * 60 + sec
end

return iso_to_unix
