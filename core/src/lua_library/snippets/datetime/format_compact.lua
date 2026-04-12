-- tags: datetime, format, compact, yyyymmdd
-- desc: Format compact datetime YYYYMMDD + HHMMSS to ISO 8601

local function format_compact(compact_str)
    if not compact_str or type(compact_str) ~= "string" then
        return nil
    end
    
    local function safe_sub(s, start_idx, end_idx)
        if #s >= end_idx then
            return s:sub(start_idx, end_idx)
        end
        return "00"
    end
    
    local year = safe_sub(compact_str, 1, 4)
    local month = safe_sub(compact_str, 5, 6)
    local day = safe_sub(compact_str, 7, 8)
    local hour = safe_sub(compact_str, 9, 10)
    local min = safe_sub(compact_str, 11, 12)
    local sec = safe_sub(compact_str, 13, 14)
    
    -- Validate
    local y, m, d = tonumber(year), tonumber(month), tonumber(day)
    if not y or y < 1 or not m or m < 1 or m > 12 or not d or d < 1 or d > 31 then
        return nil
    end
    
    return string.format("%s-%s-%sT%s:%s:%s.000Z", year, month, day, hour, min, sec)
end

return format_compact
