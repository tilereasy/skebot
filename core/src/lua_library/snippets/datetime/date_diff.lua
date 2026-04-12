-- tags: datetime, diff, days, seconds, calculate
-- desc: Calculate difference between two dates in days and seconds

local function date_diff(date1, date2)
    if not date1 or not date2 then
        return nil, nil
    end
    
    -- Simple parser for ISO format
    local function parse_date(d)
        local y, m, day, h, min, s = d:match("(%d%d%d%d)%-(%d%d)%-(%d%d)[T ](%d%d):(%d%d):(%d%d)")
        if y then
            return tonumber(y), tonumber(m), tonumber(day), tonumber(h), tonumber(min), tonumber(s or 0)
        end
        return nil
    end
    
    local d1 = {parse_date(date1)}
    local d2 = {parse_date(date2)}
    
    if #d1 == 0 or #d2 == 0 then
        return nil, nil
    end
    
    local days_in_month = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31}
    local function is_leap(y)
        return (y % 4 == 0 and y % 100 ~= 0) or (y % 400 == 0)
    end
    
    local function to_days(y, m, d)
        local days = 0
        for yy = 1970, y - 1 do
            days = days + (is_leap(yy) and 366 or 365)
        end
        for mm = 1, m - 1 do
            local dim = days_in_month[mm]
            if mm == 2 and is_leap(y) then
                dim = 29
            end
            days = days + dim
        end
        return days + d - 1
    end
    
    local days1 = to_days(d1[1], d1[2], d1[3])
    local days2 = to_days(d2[1], d2[2], d2[3])
    
    local sec1 = d1[4] * 3600 + d1[5] * 60 + d1[6]
    local sec2 = d2[4] * 3600 + d2[5] * 60 + d2[6]
    
    local diff_days = days2 - days1
    local diff_seconds = diff_days * 86400 + (sec2 - sec1)
    
    return diff_days, diff_seconds
end

return date_diff
