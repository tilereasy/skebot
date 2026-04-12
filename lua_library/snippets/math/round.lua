-- tags: math, round, decimal, precision
-- desc: Round number to given decimal places

local function round(num, decimals)
    decimals = decimals or 0
    local mult = 10 ^ decimals
    return math.floor(num * mult + 0.5) / mult
end

return round
