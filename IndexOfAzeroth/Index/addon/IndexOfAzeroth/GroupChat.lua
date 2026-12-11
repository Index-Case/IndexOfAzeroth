-- The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
local ADDON, ns = ...

local Plain, Call = ns.Plain, ns.Call

local K = { PREFIX = "IndexGroup", VERSION = "2", SEP = "^", MOST = 250, FIELDS = 15, PACE = 2, GATHER = 1,
            ASK_EVERY = 10, OFFER_EVERY = 30, FLOOD = 10, FLOOD_WINDOW = 10, PLAN = 24, NAME = 24, KIND = 12,
            LABEL = 60, OFFER_NAME = 60, THING = 32, COUNTS = 3, NUMBER = 999, SID = 9999, PLAN_VERSION = 999999,
            REPLY_MIN = 0.5, REPLY_MOST = 2, UNLOAD_MOST = 60, WHY = 16 }
K.REASONS = { "break", "food", "repair", "soon" }
function K.Reason(why)
  for _, r in ipairs(K.REASONS) do if r == why then return r end end
end
K.MARKS, K.RUN = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz+-", "."
ns.GroupChat = K

local CHANNELS = { PARTY = true, RAID = true, INSTANCE_CHAT = true }
local STATUS_CODE = { online = "O", busy = "B" }
local CODE_STATUS = { O = "online", B = "busy" }


local function Epic()
  local shared = type(IndexOfAzerothShared) == "table" and IndexOfAzerothShared or nil
  return shared and type(shared.epic) == "table" and shared.epic or nil
end
local function PlanId(v)
  if type(v) == "string" and #v <= K.PLAN and v:match("^[%w%-]+$") then return v end
end
function K.Status()
  local group = type(IndexOfAzerothShared) == "table" and IndexOfAzerothShared.group
  local s = type(group) == "table" and group.status
  return (s == "busy" or s == "invisible") and s or "online"
end
function K.Record()
  local epic = Epic()
  local sync = epic and epic.group
  if type(sync) ~= "table" or not PlanId(sync.id) or type(sync.members) ~= "table" then return nil end
  return sync
end
function K.Sync()
  if K.Status() == "invisible" then return nil end
  return K.Record()
end

function K.Short(name)
  if type(name) ~= "string" then return nil end
  return name:match("^([^%-]+)") or name
end
local function Guid(v)
  if type(v) == "string" and v:match("^Player%-%d+%-%x+$") and #v <= 40 then return v end
end
function K.Members(sync)
  local out, seen = {}, {}
  for _, g in ipairs(sync and sync.members or {}) do
    g = Guid(g)
    if g and not seen[g] then seen[g] = true; out[#out + 1] = g end
  end
  return out
end
function K.Me() return Guid(Plain(Call(UnitGUID, "player"))) end
function K.Roster()
  local now = GetTime()
  if K.rosterAt == now and K.roster then return K.roster end
  local out = {}
  for _, unit in ipairs(ns.GroupUnits()) do
    if not Plain(Call(UnitIsUnit, unit, "player")) then
      local g = Guid(Plain(Call(UnitGUID, unit)))
      if g then out[g] = unit end
    end
  end
  K.roster, K.rosterAt = out, now
  return out
end
function K.NameOf(who)
  if who == K.Me() then return K.Short(Plain(Call(UnitName, "player"))) or "?" end
  local unit = K.Roster()[who]
  local name = unit and Plain(Call(UnitName, unit))
  local sync = K.Record()
  name = name or (sync and type(sync.names) == "table" and sync.names[who])
  return K.Short(name) or "?"
end
function K.Tag() return ((K.Me() or ""):gsub("^Player%-", "")) end


local function DoneState(state)
  local G = ns.GUIDE
  return G ~= nil and (state == G.DONE or state == G.HELD or state == G.SKIPPED or state == G.PARKED)
end
function K.Progress(g)
  local done, open = {}, nil
  for i, s in ipairs(g.steps) do
    local sid = tonumber(s.sid)
    if sid then
      done[sid] = DoneState(g.state[i])
      if not done[sid] and (not open or sid < open) then open = sid end
    end
  end
  local above = {}
  for sid, d in pairs(done) do
    if d and open and sid > open then above[sid] = true end
  end
  return open or 0, above
end
function K.DoneMap(first, done, room)
  local top = 0
  for sid in pairs(done) do if sid > top then top = sid end end
  local out, n, empty = {}, 0, 0
  local function Put(text)
    if n + #text > room then return false end
    out[#out + 1], n = text, n + #text
    return true
  end
  local function Mark(v) return K.MARKS:sub(v + 1, v + 1) end
  local function Flush()
    local run = empty
    empty = 0
    if run == 0 then return true end
    if run < 4 then return Put(string.rep("0", run)) end
    return Put(K.RUN .. Mark(math.floor(run / 64)) .. Mark(run % 64))
  end
  for at = first + 1, top, 6 do
    local v = 0
    for k = 0, 5 do if done[at + k] then v = v + 2 ^ k end end
    if v == 0 then
      empty = empty + 1
    elseif not (Flush() and Put(K.MARKS:sub(v + 1, v + 1))) then
      break
    end
  end
  return table.concat(out)
end
function K.ReadDone(first, map)
  if type(map) ~= "string" or map:find("[^%w%+%-%.]") then return nil end
  local done, at, i = {}, first + 1, 1
  while i <= #map do
    local c = map:sub(i, i)
    if c == K.RUN then
      local hi, lo = map:sub(i + 1, i + 1), map:sub(i + 2, i + 2)
      hi, lo = hi ~= "" and K.MARKS:find(hi, 1, true), lo ~= "" and K.MARKS:find(lo, 1, true)
      local run = hi and lo and (hi - 1) * 64 + lo - 1
      if not run or run < 4 then return nil end
      at, i = at + 6 * run, i + 3
    else
      local v = K.MARKS:find(c, 1, true) - 1
      for k = 0, 5 do
        if math.floor(v / 2 ^ k) % 2 == 1 and at + k <= K.SID then done[at + k] = true end
      end
      at, i = at + 6, i + 1
    end
  end
  return done
end
function K.Counts(s)
  local out = {}
  local one = ns.StepObjective and ns.StepObjective(s)
  local list = one and { one } or (s.ids and s.ids[1] and ns.QuestObjectives(s.ids[1])) or {}
  for _, o in ipairs(list) do
    local have, need, text = Plain(o.numFulfilled), Plain(o.numRequired), Plain(o.text)
    if #out < K.COUNTS and type(have) == "number" and type(need) == "number" and need > 0 then
      out[#out + 1] = { have = have, need = need, thing = ns.ObjectiveThing(text) }
    end
  end
  return out
end
function K.Mine()
  local g, record = ns.GuideInfo and ns.GuideInfo(), K.Record()
  if not (g and record) then return nil end
  local first, done = K.Progress(g)
  local s
  for _, step in ipairs(g.steps) do if first > 0 and tonumber(step.sid) == first then s = step end end
  local label = s or (g.cur and g.steps[g.cur])
  return { version = tonumber(record.version) or 0, status = K.Status(), first = first, done = done,
           label = label and ((label.text ~= "" and label.text) or label.name) or "", counts = s and K.Counts(s) or {} }
end


function K.Clean(text, most)
  if type(text) ~= "string" then return "" end
  return (text:gsub("[%c|%^/]", "")):sub(1, most)
end
local function Number(v, most)
  return tostring(math.max(0, math.min(most, math.floor(tonumber(v) or 0))))
end
function K.Write(kind, plan, ...)
  return table.concat({ kind, K.VERSION, plan, K.Tag(), ... }, K.SEP):sub(1, K.MOST)
end
function K.WriteState(plan, st)
  local counts = {}
  for i = 1, math.min(K.COUNTS, #st.counts) do
    local c = st.counts[i]
    counts[i] = Number(c.have, K.NUMBER) .. "/" .. Number(c.need, K.NUMBER) .. "/" .. K.Clean(c.thing, K.THING)
  end
  return K.Write("S", plan, Number(st.version, K.PLAN_VERSION), STATUS_CODE[st.status] or "O",
    Number(st.first, K.SID), K.Clean(st.label, K.LABEL), unpack(counts))
end
function K.WriteDone(plan, st)
  local head = K.Write("D", plan, Number(st.first, K.SID), "")
  return head .. K.DoneMap(st.first, st.done or {}, K.MOST - #head)
end
function K.WriteOffer(o)
  local again = o.again and (o.again:gsub("^Player%-", "")) or nil
  return K.Write("O", o.id, K.Clean(o.kind, K.KIND), K.Clean(o.name, K.OFFER_NAME), again)
end


local function Digits(v, most, long)
  if type(v) ~= "string" or #v > (long or 4) or not v:match("^%d+$") then return nil end
  v = tonumber(v)
  return v <= most and v or nil
end
local function Words(v, most)
  if type(v) ~= "string" or #v > most or v:find("[%c|]") then return nil end
  return v
end

K.KINDS = {
  H = { sync = true, Read = function(f) if #f == 0 then return {} end end },
  L = { sync = true, Read = function(f) if #f == 0 then return {} end end },
  D = { sync = true, Read = function(f)
    local first = #f == 2 and Digits(f[1], K.SID)
    local done = first and K.ReadDone(first, f[2])
    if done then return { first = first, done = done } end
  end },
  S = { sync = true, Read = function(f)
    if #f < 4 or #f > 4 + K.COUNTS then return nil end
    local version, status, first = Digits(f[1], K.PLAN_VERSION, 6), CODE_STATUS[f[2]], Digits(f[3], K.SID)
    local label = Words(f[4], K.LABEL)
    if not (version and status and first and label) then return nil end
    local st = { version = version, status = status, first = first, label = label, counts = {} }
    for i = 5, #f do
      local have, need, thing = f[i]:match("^(%d+)/(%d+)/(.*)$")
      have, need, thing = Digits(have, K.NUMBER), Digits(need, K.NUMBER), Words(thing, K.THING)
      if not (have and need and thing and need > 0) then return nil end
      st.counts[#st.counts + 1] = { have = math.min(have, need), need = need, thing = thing }
    end
    return st
  end },
  O = { sync = false, Read = function(f)
    if #f ~= 2 and #f ~= 3 then return nil end
    local kind, name = f[1], Words(f[2], K.OFFER_NAME)
    if not (name and type(kind) == "string" and #kind <= K.KIND and kind:match("^%a+$")) then return nil end
    local again = f[3] and type(f[3]) == "string" and f[3]:match("^%d+%-%x+$") and Guid("Player-" .. f[3])
    if f[3] and not again then return nil end
    return { kind = kind, name = name, again = again or nil }
  end },
  A = { sync = false, Read = function(f) if #f == 1 and (f[1] == "1" or f[1] == "0") then return { yes = f[1] == "1" } end end },
  U = { sync = true, Read = function(f) if #f == 0 then return {} end end },
  R = { sync = true, Read = function(f)
    if (#f ~= 1 and #f ~= 2) or (f[1] ~= "1" and f[1] ~= "0") then return nil end
    local why = f[2]
    if why and not (#why <= K.WHY and why:match("^%l+$")) then return nil end
    return { ready = f[1] == "1", why = f[1] == "0" and why or nil }
  end },
}

K.heard = {}
K.seen = {}
K.recent = {}

local function Sender(tag, sender)
  local who = type(tag) == "string" and tag:match("^%d+%-%x+$") and Guid("Player-" .. tag)
  local unit = who and who ~= K.Me() and K.Roster()[who]
  if not unit or K.Short(Plain(Call(UnitName, unit))) ~= K.Short(sender) then return nil end
  return who
end
function K.Hear(prefix, text, channel, sender)
  if prefix ~= K.PREFIX or not CHANNELS[channel] then return false end
  if type(text) ~= "string" or #text > 255 or text:find("[%c|]") then return false end
  local f, n = {}, 0
  for part in (text .. K.SEP):gmatch("(.-)%" .. K.SEP) do
    n = n + 1
    if n > K.FIELDS then return false end
    f[n] = part
  end
  local kind = K.KINDS[f[1]]
  local who = kind and f[2] == K.VERSION and PlanId(f[3]) and Sender(f[4], sender)
  if not who then return false end
  if kind.sync then
    local sync = K.Sync()
    if not sync or f[3] ~= sync.id then return false end
    local member = (K.PlanList() or {})[who] ~= nil
    for _, g in ipairs(K.Members(sync)) do if g == who then member = true end end
    if not member then return false end
  end
  if K.Flooding(who) then return false end
  local got = kind.Read({ unpack(f, 5, n) })
  if not got then return false end
  got.plan = f[3]
  if K.heard[who] then K.heard[who].unloadAt = nil end
  K.On[f[1]](who, got)
  K.Moved()
  return true
end
function K.Flooding(who)
  local now, kept = GetTime(), {}
  for _, t in ipairs(K.recent[who] or {}) do if now - t < K.FLOOD_WINDOW then kept[#kept + 1] = t end end
  kept[#kept + 1] = now
  K.recent[who] = kept
  return #kept > K.FLOOD
end

K.On = {
  H = function(who) K.seen[who] = true; K.ReplySoon() end,
  S = function(who, st)
    K.seen[who] = true
    K.heard[who] = K.heard[who] or {}
    K.heard[who].state, K.heard[who].left = st, nil
  end,
  D = function(who, d) K.seen[who] = true; K.heard[who] = K.heard[who] or {}; K.heard[who].done = d end,
  L = function(who) K.heard[who] = K.heard[who] or {}; K.heard[who].left = true end,
  O = function(who, o) o.owner = who; K.Offered(o) end,
  A = function(who, a)
    K.answers[a.plan] = K.answers[a.plan] or {}
    K.answers[a.plan][who] = a.yes
    K.AnswerHeard(who, a)
  end,
  U = function(who) K.heard[who] = K.heard[who] or {}; K.heard[who].unloadAt = GetTime() end,
  R = function(who, r) K.heard[who] = K.heard[who] or {}; K.heard[who].mark = { ready = r.ready, why = r.why } end,
}
K.answers = {}
function K.Unloading()
  local sync = K.Sync()
  if sync then K.Send(K.Write("U", sync.id)) end
end
function K.Unloaded(who)
  local at = K.heard[who] and K.heard[who].unloadAt
  return at ~= nil and GetTime() - at < K.UNLOAD_MOST
end


local function Answered()
  local sv = ns.GuideSaved()
  sv.groupAnswered = type(sv.groupAnswered) == "table" and sv.groupAnswered or {}
  return sv.groupAnswered
end
function K.Offered(o)
  local again = o.again ~= nil and o.again == K.Me()
  if K.Status() ~= "online" or (Answered()[o.plan] and not again) or (o.again and not again) then return end
  local sync = K.Record()
  if sync and sync.id == o.plan then return end
  o.again = again or nil
  K.offer = o
  if not (ns.guideCard and ns.guideCard:IsShown()) and ns.Print then ns.Print(K.OfferWords(o).chat) end
  if ns.GroupPanel then ns.GroupPanel.Notice() end
end
K.ASK_AGAIN = 2
function K.AskAgain(who)
  local sync, epic = K.Record(), Epic()
  who = Guid(who)
  if not (sync and who and PlanId(sync.id)) then return end
  local w = ns.NewWriter()
  w:u8(K.ANSWER_FRAME); w:u8(K.ASK_AGAIN); w:str(sync.id, K.PLAN); w:str(who, 40)
  ns.SendFrame(w.bytes, K.ANSWER_COPIES, K.ANSWER_GAP, true)
  K.out.O = K.WriteOffer({ id = sync.id, kind = "quest", name = epic and epic.name or "", again = who })
  K.askedAgain = K.askedAgain or {}
  K.askedAgain[who] = true
  K.Moved()
end
function K.Joinable()
  local group = type(IndexOfAzerothShared) == "table" and IndexOfAzerothShared.group
  local j = type(group) == "table" and type(group.join) == "table" and group.join or nil
  if not (j and PlanId(j.plan)) or K.Status() == "invisible" then return nil end
  local sync = K.Record()
  if sync and sync.id == j.plan then return nil end
  return j
end
function K.JoinPlan()
  local j = K.Joinable()
  if not j or K.joined == j.plan then return end
  K.joined = j.plan
  ns.GroupOfferAnswer(j.plan, nil, true)
  K.out.A = K.Write("A", j.plan, "1")
  local names = {}
  for _, n in ipairs(type(j.names) == "table" and j.names or {}) do names[#names + 1] = K.Short(n) end
  K.Making(j.plan, names)
  K.Moved()
end
function K.Outside()
  local group = type(IndexOfAzerothShared) == "table" and IndexOfAzerothShared.group
  local list = type(group) == "table" and type(group.outside) == "table" and group.outside or {}
  local roster, out = K.Roster(), {}
  for _, g in ipairs(list) do
    g = Guid(g)
    if g and roster[g] then out[#out + 1] = g end
  end
  return out
end
K.ANSWER_FRAME, K.ANSWER_COPIES, K.ANSWER_GAP = 55, 3, 0.1
function K.SayAnswer(plan, _, yes)
  plan = PlanId(plan)
  if not plan then return end
  local w = ns.NewWriter()
  w:u8(K.ANSWER_FRAME); w:u8(yes and 1 or 0); w:str(plan, K.PLAN)
  ns.SendFrame(w.bytes, K.ANSWER_COPIES, K.ANSWER_GAP, true)
end
ns.GroupOfferAnswer = K.SayAnswer

K.READY = 3
function K.SayReady(plan, ready, why)
  local w = ns.NewWriter()
  w:u8(K.ANSWER_FRAME); w:u8(K.READY); w:str(plan, K.PLAN); w:u8(ready and 1 or 0); w:str(why or "", K.WHY)
  ns.SendFrame(w.bytes, K.ANSWER_COPIES, K.ANSWER_GAP, true)
end
function K.SetReady(ready, why)
  local sync, list, me = K.Sync(), K.PlanList(), K.Me()
  if not (sync and list and list[me] and list[me].inPlan) then return end
  why = not ready and K.Reason(why) or nil
  K.SayReady(sync.id, ready, why)
  K.out.R = K.Write("R", sync.id, ready and "1" or "0", why)
  K.myMark = { ready = ready, why = why }
  K.Moved()
end
function K.MarkOf(who, entry)
  if not (type(entry) == "table" and entry.inPlan) then return nil end
  local live = who == K.Me() and K.myMark or (K.heard[who] and K.heard[who].mark)
  if live then return live end
  return { ready = entry.ready == true, why = type(entry.why) == "string" and entry.why or nil }
end
function K.AnswerOf(who, entry, plan)
  local heard = K.answers[plan] and K.answers[plan][who]
  if heard ~= nil then return heard and "yes" or "no" end
  return type(entry) == "table" and entry.answer or nil
end

local OFFER_KIND = { quest = ns.Word("game.group-panel.offer.kind.quest"), route = ns.Word("game.group-panel.offer.kind.route"),
                     loop = ns.Word("game.group-panel.offer.kind.loop") }
function K.OfferWords(o)
  local fill = { who = K.NameOf(o.owner), kind = OFFER_KIND[o.kind] or ns.Word("game.group-panel.offer.kind.plan"), name = o.name }
  return { title = ns.Word(o.again and "game.group-panel.offer.again" or "game.group-panel.offer.title", fill),
           text = ns.Word("game.group-panel.offer.text", fill), chat = ns.Word("game.group-panel.offer.chat", fill) }
end
function K.AnswerOffer(yes)
  local o = K.offer
  if not o then return end
  K.offer = nil
  Answered()[o.plan] = true
  ns.GroupOfferAnswer(o.plan, o.owner, yes)
  K.out.A = K.Write("A", o.plan, yes and "1" or "0")
  if yes then K.Making(o.plan, { K.NameOf(o.owner) }) end
  K.Moved()
end


function K.Making(plan, names)
  plan = PlanId(plan)
  if not plan then return end
  local m = K.making
  local list = (m and m.plan == plan) and m.names or {}
  for _, name in ipairs(names) do
    local seen = false
    for _, n in ipairs(list) do if n == name then seen = true end end
    if not seen then list[#list + 1] = name end
  end
  local fresh = not (m and m.plan == plan)
  K.making = { plan = plan, names = list }
  if fresh and ns.GroupPanel then ns.GroupPanel.Notice() end
  K.Moved()
end
function K.AnswerHeard(who, a)
  if a.yes and K.myOffer == a.plan then K.Making(a.plan, { K.NameOf(who) }) end
end


K.sent = { text = nil, at = -100, askAt = -100, offerAt = -100 }
K.out = {}
function K.Channel()
  local home, instance = LE_PARTY_CATEGORY_HOME or 1, LE_PARTY_CATEGORY_INSTANCE or 2
  if Plain(Call(IsInGroup, instance)) and not Plain(Call(IsInGroup, home)) then return "INSTANCE_CHAT" end
  if Plain(Call(IsInRaid)) then return "RAID" end
  if Plain(Call(IsInGroup)) then return "PARTY" end
end
local function Sent(result)
  local ok = Enum and Enum.SendAddonMessageResult and Enum.SendAddonMessageResult.Success
  return result == nil or result == true or result == 0 or (ok ~= nil and result == ok)
end
function K.Send(text)
  local channel = K.Channel()
  if not channel or Plain(Call(C_ChatInfo.InChatMessagingLockdown)) then return false end
  local ok, result = pcall(C_ChatInfo.SendAddonMessage, K.PREFIX, text, channel)
  return ok and Sent(result)
end
function K.ReplySoon()
  if K.replyAt then return end
  K.replyAt = GetTime() + K.REPLY_MIN + math.random() * (K.REPLY_MOST - K.REPLY_MIN)
end
function K.Ask()
  local sync = K.Sync()
  if sync and GetTime() - K.sent.askAt >= K.ASK_EVERY then K.out.H = K.Write("H", sync.id) end
end
function K.Leave(plan)
  K.out = { L = K.Write("L", plan) }
end
function K.Offer(o)
  if type(o) ~= "table" or not PlanId(o.id) or K.Status() == "invisible" then return end
  K.myOffer = o.id
  local roster, any = K.Roster(), false
  for _, who in ipairs(type(o.waiting) == "table" and o.waiting or {}) do
    if roster[who] then any = true end
  end
  if not any or GetTime() - K.sent.offerAt < K.OFFER_EVERY then return end
  K.out.O = K.WriteOffer({ id = o.id, kind = o.kind, name = o.name })
end
ns.GroupOffer = K.Offer
function K.OfferStart(name)
  local group = type(IndexOfAzerothShared) == "table" and IndexOfAzerothShared.group
  local o = type(group) == "table" and group.offer
  if type(o) ~= "table" or not PlanId(o.id) or type(name) ~= "string" then return end
  K.sent.offerAt = -100
  K.Offer({ id = o.id, kind = "quest", name = name, waiting = o.waiting })
end

function K.Tick()
  local sync, now = K.Sync(), GetTime()
  if sync then
    local mine = K.Mine()
    if mine then
      local text, done = K.WriteState(sync.id, mine), K.WriteDone(sync.id, mine)
      if text ~= K.sent.text and text ~= K.out.S then K.out.S, K.changedAt = text, now end
      if done ~= K.sent.done and done ~= K.out.D then K.out.D, K.changedAt = done, now end
      if K.replyAt and now >= K.replyAt then K.out.S, K.out.D, K.changedAt, K.replyAt = text, done, now - K.GATHER, nil end
    end
  end
  if now - K.sent.at < K.PACE then return end
  for _, kind in ipairs({ "L", "A", "R", "O", "H", "S", "D" }) do
    local text = K.out[kind]
    if text and ((kind ~= "S" and kind ~= "D") or now - (K.changedAt or 0) >= K.GATHER) then
      if K.Send(text) then
        K.out[kind], K.sent.at = nil, now
        if kind == "S" or kind == "D" then K.sent[kind == "S" and "text" or "done"] = text end
        if kind == "H" then K.sent.askAt = now end
        if kind == "O" then K.sent.offerAt = now end
      end
      return
    end
  end
end

function K.RosterChanged()
  K.roster = nil
  local epic = Epic()
  if epic and epic.offer then K.Offer(epic.offer) end
  local sync = K.Sync()
  if not sync then return end
  local roster, fresh = K.Roster(), false
  K.online = K.online or {}
  for _, who in ipairs(K.Members(sync)) do
    local unit = roster[who]
    local on = unit ~= nil and Plain(Call(UnitIsConnected, unit)) and true or false
    if unit and not K.seen[who] then K.seen[who], fresh = true, true end
    if on and K.online[who] == false then fresh = true end
    K.online[who] = unit and on or nil
  end
  if fresh then K.Ask(); K.sent.text, K.sent.done = nil, nil; K.ReplySoon() end
  K.Moved()
end
function K.Moved()
  if ns.GuideEvaluate then pcall(ns.GuideEvaluate) end
  if ns.CardRender then pcall(ns.CardRender) end
  if ns.GroupPanel then ns.GroupPanel.Render() end
end


function K.PlanList()
  local group = type(IndexOfAzerothShared) == "table" and IndexOfAzerothShared.group
  local plan = type(group) == "table" and type(group.plan) == "table" and group.plan or nil
  local sync = K.Record()
  if not (plan and sync and plan.id == sync.id and type(plan.members) == "table") then return nil end
  local out = {}
  for _, m in ipairs(plan.members) do
    local g = type(m) == "table" and Guid(m.guid)
    if g then out[g] = m end
  end
  return out
end
function K.LoadedVersion(who)
  if who == K.Me() then
    local sync = K.Record()
    return sync and tonumber(sync.version)
  end
  local st = K.heard[who] and K.heard[who].state
  return st and st.version
end
function K.NeedsReload(who, entry)
  local want = type(entry) == "table" and tonumber(entry.reload)
  if not want then return false end
  local have = K.LoadedVersion(who)
  return not have or have < want
end

function K.PanelMembers()
  local sync = K.Sync()
  if not sync then return {} end
  local roster, g = K.Roster(), ns.GuideInfo and ns.GuideInfo()
  local cur = g and g.cur and g.steps[g.cur]
  local _, myClass = Call(UnitClass, "player")
  local me, list = K.Me(), K.PlanList()
  local out = { { guid = me, name = K.NameOf(me), class = Plain(myClass), you = true,
                  status = Plain(Call(UnitIsAFK, "player")) and "away" or K.Status(),
                  step = cur and ((cur.text ~= "" and cur.text) or cur.name), counts = cur and K.Counts(cur) or {} } }
  local shown = { [me] = out[1] }
  for _, who in ipairs(K.Members(sync)) do
    local unit = roster[who]
    if who ~= me and (unit or K.seen[who]) then
      local heard = K.heard[who] or {}
      local st = heard.state
      local class = unit and select(2, Call(UnitClass, unit))
      local m = { guid = who, name = K.NameOf(who), class = Plain(class), status = st and st.status or "online",
                  step = st and st.label, counts = st and st.counts or {} }
      if unit and Plain(Call(UnitIsAFK, unit)) then m.status = "away" end
      if K.Unloaded(who) then m.status = "reloading" end
      if not unit or heard.left then m.gone = "left"
      elseif not Plain(Call(UnitIsConnected, unit)) then m.gone = "offline" end
      out[#out + 1], shown[who] = m, m
    end
  end
  local asked = {}
  for who in pairs(list or {}) do
    if not shown[who] and roster[who] then asked[#asked + 1] = who end
  end
  table.sort(asked, function(a, b) return K.NameOf(a) < K.NameOf(b) end)
  for _, who in ipairs(sync.owner == me and K.Outside() or {}) do
    if not shown[who] and not (list and list[who]) then asked[#asked + 1] = who end
  end
  for _, who in ipairs(asked) do
    local _, class = Call(UnitClass, roster[who])
    local m = { guid = who, name = K.NameOf(who), class = Plain(class), notIn = true,
                status = Plain(Call(UnitIsAFK, roster[who])) and "away" or "online", counts = {} }
    out[#out + 1], shown[who] = m, m
  end
  for _, who in ipairs(sync.owner == me and K.Outside() or {}) do
    local m = shown[who]
    if m then m.outside, m.asked = true, K.askedAgain and K.askedAgain[who] or nil end
  end
  for _, m in ipairs(out) do
    m.holder = m.guid ~= nil and m.guid == sync.owner or nil
    local entry = list and list[m.guid]
    if list then
      m.answer = not m.holder and (K.AnswerOf(m.guid, entry, sync.id) or (not m.notIn and "yes") or "asked") or nil
      m.inPlan = m.holder or m.answer == "yes"
      m.mark = m.inPlan and not m.gone and K.MarkOf(m.guid, { inPlan = true, ready = entry and entry.ready,
                                                              why = entry and entry.why }) or nil
      m.reload = K.NeedsReload(m.guid, entry)
    end
  end
  return out
end
function K.Everyone(members)
  local n = 0
  for _, m in ipairs(members) do
    if m.inPlan then
      if m.gone or not (m.mark and m.mark.ready) then return false end
      n = n + 1
    end
  end
  return n >= 2
end
function K.MineInPlan(members)
  local m = members[1]
  return m and m.you and m.inPlan and m or nil
end

local function SaysDone(heard, sid)
  local d = heard.done or (heard.state and { first = heard.state.first, done = {} })
  if d.first == 0 or sid < d.first then return true end
  return d.done[sid] == true
end
local function MemberDone(s, sid, unit, heard)
  local q = s.ids and s.ids[1]
  if q and s.kind == "T" then return not ns.MemberOnQuest(unit, q) end
  if q and s.kind == "P" and ns.MemberOnQuest(unit, q) then return true end
  return not (heard.state or heard.done) or SaysDone(heard, sid)
end
function K.CountsOf(who, s)
  local sid, heard = tonumber(s and s.sid), who and K.heard[who]
  local st = heard and not heard.left and heard.state
  if sid and st and st.first == sid and st.counts[1] then return st.counts end
  return nil
end
function K.WaitingFor(s)
  local sid, sync = tonumber(s and s.sid), K.Sync()
  if not (sid and sync and type(s.mb) == "table") then return {} end
  local me, taking, roster = K.Me(), {}, K.Roster()
  for _, who in ipairs(K.Members(sync)) do taking[who] = true end
  local mine, out, seen = false, {}, {}
  for _, who in ipairs(s.mb) do
    if who == me then
      mine = true
    elseif taking[who] and not seen[who] then
      seen[who] = true
      local unit, heard = roster[who], K.heard[who] or {}
      if unit and not heard.left and Plain(Call(UnitIsConnected, unit)) then
        if not MemberDone(s, sid, unit, heard) then
          out[#out + 1] = { guid = who, name = K.NameOf(who), counts = K.CountsOf(who, s) or {} }
        end
      end
    end
  end
  return mine and out or {}
end
function K.Names(names)
  if #names <= 1 then return names[1] or "" end
  return ns.Word("game.group-panel.and", { a = table.concat(names, ", ", 1, #names - 1), b = names[#names] })
end
function K.WaitingLine(list)
  local names = {}
  for _, h in ipairs(type(list) == "table" and list or {}) do
    local c = type(h) == "table" and type(h.counts) == "table" and h.counts[1]
    local count = type(c) == "table" and ns.Word("game.group-panel.count", { thing = c.thing, have = c.have, need = c.need })
    local name = type(h) == "table" and K.Short(h.name)
    if name then names[#names + 1] = count and ns.Word("game.group-panel.waiting-count", { name = name, count = count }) or name end
  end
  return names[1] and ns.Word("game.group-panel.waiting", { names = K.Names(names) }) or nil
end
function K.Waiting(members)
  local g, G = ns.GuideInfo and ns.GuideInfo(), ns.GUIDE
  if not (g and g.cur and G and g.state[g.cur] == G.HELD) then return nil end
  local gone, list = {}, {}
  for _, m in ipairs(members) do if m.gone and m.guid then gone[m.guid] = true end end
  for _, h in ipairs(ns.GuideWaiting(g.cur)) do
    if type(h) == "table" and not (h.guid and gone[h.guid]) then list[#list + 1] = h end
  end
  return K.WaitingLine(list)
end


K.registered = Call(C_ChatInfo.RegisterAddonMessagePrefix, K.PREFIX)
ns.On("CHAT_MSG_ADDON", function(_, prefix, text, channel, sender)
  K.Hear(Plain(prefix), Plain(text), Plain(channel), Plain(sender))
end)
ns.On({ "GROUP_ROSTER_UPDATE", "GROUP_LEFT", "UNIT_CONNECTION" }, function() K.RosterChanged() end)
ns.On("PLAYER_FLAGS_CHANGED", function() if ns.GroupPanel then ns.GroupPanel.Render() end end)
ns.On("PLAYER_LOGIN", function()
  local record = K.Record()
  if K.Status() == "invisible" and record then K.Leave(record.id) end
  if K.Sync() then K.Ask(); K.ReplySoon() end
  K.RosterChanged()
end)
if C_Timer.NewTicker then
  C_Timer.NewTicker(0.5, function()
    local ok, err = pcall(K.Tick)
    if not ok then ns.Report(ns.Word("game.group-panel.chat-name"), err) end
  end)
end
