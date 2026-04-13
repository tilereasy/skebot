-- tags: datetime, add, subtract, offset, duration
-- desc: Add or subtract seconds/minutes/hours/days to timestamp

local function add_seconds(ts, n) return ts + n end
local function add_minutes(ts, n) return ts + n * 60 end
local function add_hours(ts, n) return ts + n * 3600 end
local function add_days(ts, n) return ts + n * 86400 end

return {
    seconds = add_seconds,
    minutes = add_minutes,
    hours = add_hours,
    days = add_days,
}