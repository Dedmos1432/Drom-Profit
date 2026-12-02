-- KEYS: authority, slot, flight (when needed), cache (publish only).
-- ARGV: operation, expected generation, policy signature, owner, operation arguments.
local action, generation, policy, owner = ARGV[1], ARGV[2], ARGV[3], ARGV[4]
local clock = redis.call('TIME')
local now = tonumber(clock[1]) * 1000 + math.floor(tonumber(clock[2]) / 1000)

local function read(key)
    local raw = redis.call('GET', key)
    if not raw then return nil end
    local ok, value = pcall(cjson.decode, raw)
    if ok and type(value) == 'table' then return value end
end

local function unavailable()
    return {'unavailable'}
end

local state = read(KEYS[1])
if not state or redis.call('PTTL', KEYS[1]) ~= -1 or state.generation ~= generation or state.policy ~= policy
    or type(state.next_start) ~= 'number' or type(state.cooldown_until) ~= 'number'
    or state.next_start < 0 or state.cooldown_until < 0
    or (state.status ~= 'ready' and state.status ~= 'pending') then
    return unavailable()
end
local pending = state.pending
if (state.status == 'pending') ~= (type(pending) == 'table') then
    return unavailable()
end
local slot = redis.call('GET', KEYS[2])
local active_slot = pending and slot and slot == pending.id
if action == 'ready' then
    if pending and not active_slot then return unavailable() end
    return {'ok'}
end

local flight = read(KEYS[3])
local owns = flight and flight.owner == owner and flight.generation == generation
    and flight.authority == KEYS[1]
local alive = owns and type(flight.deadline) == 'number' and now < flight.deadline

local function save()
    redis.call('SET', KEYS[1], cjson.encode(state))
end

local function cooldown()
    return {'cooldown', math.ceil((state.cooldown_until - now) / 1000)}
end

if action == 'release' then
    if owns and (not pending or pending.owner ~= owner) then
        redis.call('DEL', KEYS[3])
        return {'ok'}
    end
    return unavailable()
end

if action == 'acquire' then
    if pending and not active_slot then return unavailable() end
    if state.cooldown_until > now then return cooldown() end
    local budget = tonumber(ARGV[5])
    if budget <= 0 then return unavailable() end
    local created = redis.call('SET', KEYS[3], cjson.encode({
        owner = owner, generation = generation, authority = KEYS[1], deadline = now + budget
    }), 'NX', 'PX', ARGV[6])
    if not created then return {'wait', 50} end
    return {'ok'}
end

if not owns then return unavailable() end

if action == 'reserve' then
    if not alive then return unavailable() end
    if pending and not active_slot then return unavailable() end
    if state.cooldown_until > now then return cooldown() end
    if pending or slot then return {'wait', 50} end
    if state.next_start > now then return {'wait', state.next_start - now} end
    local window = math.min(tonumber(ARGV[6]), flight.deadline - now)
    if window <= 0 then return unavailable() end
    state.status = 'pending'
    state.next_start = now + window + tonumber(ARGV[7])
    state.pending = {id = ARGV[5], owner = owner, flight = KEYS[3],
                     start_by = now + window, started = false}
    -- If a slot write fails after this write, the durable marker still fences egress.
    save()
    flight.completed = false
    redis.call('SET', KEYS[3], cjson.encode(flight), 'KEEPTTL')
    redis.call('SET', KEYS[2], ARGV[5], 'PX', ARGV[8])
    return {'ok', window}
end

if action == 'publish' then
    local expires = tonumber(ARGV[6])
    if not alive or not flight.completed or (pending and (not active_slot or pending.owner == owner)) then
        return unavailable()
    end
    if expires <= now then return unavailable() end
    redis.call('SET', KEYS[4], ARGV[5], 'PXAT', ARGV[6])
    return {'ok'}
end

if not active_slot or pending.id ~= ARGV[5] or pending.owner ~= owner
    or pending.flight ~= KEYS[3] then
    return unavailable()
end

if action == 'start' then
    if not alive or pending.started or type(pending.start_by) ~= 'number' or now >= pending.start_by
        or state.cooldown_until > now then return unavailable() end
    pending.started = true
    save()
    return {'ok'}
end

if action == 'finish' or action == 'unsent' or action == 'limited' then
    if action ~= 'unsent' and not pending.started then return unavailable() end
    local seconds
    if action == 'limited' then
        local delay = tonumber(ARGV[6])
        -- Keep the unresolved marker if the duration cannot be represented safely.
        if not delay or delay > math.floor((8796093022207 - now) / 1000) then
            state.status = 'paused'
            save()
            return unavailable()
        end
        state.cooldown_until = math.max(state.cooldown_until, now + delay * 1000)
        seconds = math.ceil((state.cooldown_until - now) / 1000)
    end
    if action == 'finish' then
        flight.completed = true
        redis.call('SET', KEYS[3], cjson.encode(flight), 'KEEPTTL')
    end
    state.status = 'ready'
    state.pending = nil
    save()
    redis.call('DEL', KEYS[2])
    if seconds then return {'cooldown', seconds} end
    return {'ok'}
end

return unavailable()
