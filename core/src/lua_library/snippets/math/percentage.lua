-- tags: math, percent, ratio, fraction
-- desc: Calculate percentage and ratio between values

local function percentage(part, total)
    if total == 0 then return 0 end
    return (part / total) * 100
end

local function ratio(a, b)
    if b == 0 then return 0 end
    return a / b
end

return { percentage = percentage, ratio = ratio }