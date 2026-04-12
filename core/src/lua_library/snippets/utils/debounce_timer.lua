-- tags: utils, timer, elapsed, benchmark
-- desc: Simple elapsed time measurement using os.clock

local function start_timer()
    return os.clock()
end

local function elapsed(start)
    return os.clock() - start
end

local function elapsed_ms(start)
    return (os.clock() - start) * 1000
end

return { start = start_timer, elapsed = elapsed, elapsed_ms = elapsed_ms }