-- tags: datetime, timestamp, unix, epoch, now
-- desc: Get current unix timestamp and format as readable string

local function now()
    return os.time()
end

local function to_string(ts, fmt)
    fmt = fmt or "%Y-%m-%d %H:%M:%S"
    return os.date(fmt, ts)
end

return { now = now, to_string = to_string }