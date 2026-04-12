-- tags: datetime, parse, iso, timestamp
-- desc: Parse compact datetime string YYYYMMDDHHMMSS to ISO 8601

local function parse_datetime(raw)
    if not raw or #raw < 8 then
        return nil
    end

    local function safe_sub(s, i, j)
        if #s >= j then
            return s:sub(i, j)
        end
        return "00"
    end

    local year  = safe_sub(raw, 1, 4)
    local month = safe_sub(raw, 5, 6)
    local day   = safe_sub(raw, 7, 8)
    local hour  = safe_sub(raw, 9, 10)
    local min   = safe_sub(raw, 11, 12)
    local sec   = safe_sub(raw, 13, 14)

    return string.format(
        "%s-%s-%sT%s:%s:%s.00000Z",
        year, month, day, hour, min, sec
    )
end

return parse_datetime
