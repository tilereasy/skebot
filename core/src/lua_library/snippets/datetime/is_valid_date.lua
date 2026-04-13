-- tags: datetime, validate, date, check
-- desc: Validate date components (year, month, day) including leap years

local function is_valid_date(year, month, day)
    if not year or not month or not day then
        return false
    end
    year, month, day = tonumber(year), tonumber(month), tonumber(day)
    if not year or not month or not day then
        return false
    end
    
    if month < 1 or month > 12 or day < 1 or day > 31 then
        return false
    end
    
    local days_in_month = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31}
    
    -- Leap year check
    local is_leap = (year % 4 == 0 and year % 100 ~= 0) or (year % 400 == 0)
    if is_leap then
        days_in_month[2] = 29
    end
    
    return day <= days_in_month[month]
end

return is_valid_date
