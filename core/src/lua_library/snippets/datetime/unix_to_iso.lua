-- tags: datetime, unix, iso, timestamp, format
-- desc: Convert Unix timestamp to ISO 8601 format

local function unix_to_iso(timestamp)
    if not timestamp or type(timestamp) ~= "number" then
        return nil
    end
    
    local days_in_month = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31}
    local function is_leap(y)
        return (y % 4 == 0 and y % 100 ~= 0) or (y % 400 == 0)
    end
    
    local days_since_epoch = math.floor(timestamp / 86400)
    local seconds_of_day = timestamp % 86400
    
    local hour = math.floor(seconds_of_day / 3600)
    local min = math.floor((seconds_of_day % 3600) / 60)
    local sec = seconds_of_day % 60
    
    local year = 1970
    while true do
        local days_in_year = is_leap(year) and 366 or 365
        if days_since_epoch < days_in_year then
            break
        end
        days_since_epoch = days_since_epoch - days_in_year
        year = year + 1
    end
    
    local month = 1
    while true do
        local dim = days_in_month[month]
        if month == 2 and is_leap(year) then
            dim = 29
        end
        if days_since_epoch < dim then
            break
        end
        days_since_epoch = days_since_epoch - dim
        month = month + 1
    end
    
    local day = days_since_epoch + 1
    
    return string.format("%04d-%02d-%02dT%02d:%02d:%02dZ", year, month, day, hour, min, sec)
end

return unix_to_iso
