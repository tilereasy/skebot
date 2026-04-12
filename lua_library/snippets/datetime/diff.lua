-- tags: datetime, diff, duration, seconds
-- desc: Calculate difference in seconds between two os.time timestamps

local function time_diff(t1, t2)
    return math.abs(os.difftime(t2, t1))
end

local function format_duration(seconds)
    local days    = math.floor(seconds / 86400)
    local hours   = math.floor((seconds % 86400) / 3600)
    local minutes = math.floor((seconds % 3600) / 60)
    local secs    = math.floor(seconds % 60)

    local parts = {}
    if days > 0    then parts[#parts + 1] = days .. "d" end
    if hours > 0   then parts[#parts + 1] = hours .. "h" end
    if minutes > 0 then parts[#parts + 1] = minutes .. "m" end
    if secs > 0 or #parts == 0 then
        parts[#parts + 1] = secs .. "s"
    end

    return table.concat(parts, " ")
end

return {
    time_diff = time_diff,
    format_duration = format_duration,
}
