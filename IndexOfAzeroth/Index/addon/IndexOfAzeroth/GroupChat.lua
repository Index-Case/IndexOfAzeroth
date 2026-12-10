-- The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
local ADDON, ns = ...

local Plain, Call = ns.Plain, ns.Call

local K = { PREFIX = "IndexGroup", VERSION = "1", SEP = "^", MOST = 250, FIELDS = 14, PACE = 2, GATHER = 1,
            ASK_EVERY = 10, OFFER_EVERY = 30, FLOOD = 10, FLOOD_WINDOW = 10, PLAN = 24, NAME = 24, KIND = 12,
            LABEL = 60, OFFER_NAME = 60, THING = 32, COUNTS = 3, NUMBER = 999, SID = 9999, PLAN_VERSION = 999999,
            BITS = 32, REPLY_MIN = 0.5, REPLY_MOST = 2 }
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
function K.Members(sync)
  local out, seen = {}, {}
  for _, name in ipairs(sync and sync.members or {}) do
    local short = K.Short(name)
    if short and short ~= "" and not seen[short] then seen[short] = true; out[#out + 1] = short end
  end
  return out
end
function K.Me() return K.Short(Plain(Call(UnitName, "player"))) end
function K.Roster()
  local now = GetTime()
  if K.rosterAt == now and K.roster then return K.roster end
  local out = {}
  for _, unit in ipairs(ns.GroupUnits()) do
    if not Plain(Call(UnitIsUnit, unit, "player")) then
      local name = K.Short(Plain(Call(UnitName, unit)))
      if name then out[name] = unit end
    end
  end
  K.roster, K.rosterAt = out, now
  return out
end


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
  local bits = 0
  for k = 1, K.BITS do
    if open and done[open + k] then bits = bits + 2 ^ (k - 1) end
  end
  return open or 0, bits
end
function K.Hex(bits)
  local hi = math.floor(bits / 65536)
  return string.format("%04x%04x", hi, bits - hi * 65536)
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
  local first, bits = K.Progress(g)
  local s
  for _, step in ipairs(g.steps) do if first > 0 and tonumber(step.sid) == first then s = step end end
  local label = s or (g.cur and g.steps[g.cur])
  return { version = tonumber(record.version) or 0, status = K.Status(), first = first, bits = bits,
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
  return table.concat({ kind, K.VERSION, plan, ... }, K.SEP):sub(1, K.MOST)
end
function K.WriteState(plan, st)
  local counts = {}
  for i = 1, math.min(K.COUNTS, #st.counts) do
    local c = st.counts[i]
    counts[i] = Number(c.have, K.NUMBER) .. "/" .. Number(c.need, K.NUMBER) .. "/" .. K.Clean(c.thing, K.THING)
  end
  return K.Write("S", plan, Number(st.version, K.PLAN_VERSION), STATUS_CODE[st.status] or "O",
    Number(st.first, K.SID), K.Hex(st.bits), K.Clean(st.label, K.LABEL), unpack(counts))
end
function K.WriteOffer(o)
  return K.Write("O", o.id, K.Clean(o.owner, K.NAME), K.Clean(o.kind, K.KIND), K.Clean(o.name, K.OFFER_NAME))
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
  S = { sync = true, Read = function(f)
    if #f < 5 or #f > 5 + K.COUNTS then return nil end
    local version, status, first = Digits(f[1], K.PLAN_VERSION, 6), CODE_STATUS[f[2]], Digits(f[3], K.SID)
    local bits, label = f[4], Words(f[5], K.LABEL)
    if not (version and status and first and label and type(bits) == "string" and bits:match("^%x%x%x%x%x%x%x%x$")) then
      return nil
    end
    local st = { version = version, status = status, first = first, bits = tonumber(bits, 16), label = label, counts = {} }
    for i = 6, #f do
      local have, need, thing = f[i]:match("^(%d+)/(%d+)/(.*)$")
      have, need, thing = Digits(have, K.NUMBER), Digits(need, K.NUMBER), Words(thing, K.THING)
      if not (have and need and thing and need > 0) then return nil end
      st.counts[#st.counts + 1] = { have = math.min(have, need), need = need, thing = thing }
    end
    return st
  end },
  O = { sync = false, Read = function(f)
    if #f ~= 3 then return nil end
    local owner, kind, name = Words(f[1], K.NAME), f[2], Words(f[3], K.OFFER_NAME)
    if not (owner and name and owner:match("^[^%s%-]+") and type(kind) == "string" and #kind <= K.KIND
        and kind:match("^%a+$")) then
      return nil
    end
    return { owner = owner, kind = kind, name = name }
  end },
  A = { sync = false, Read = function(f) if #f == 1 and (f[1] == "1" or f[1] == "0") then return { yes = f[1] == "1" } end end },
}

K.heard = {}
K.seen = {}
K.recent = {}

function K.Hear(prefix, text, channel, sender)
  if prefix ~= K.PREFIX or not CHANNELS[channel] then return false end
  if type(text) ~= "string" or #text > 255 or text:find("[%c|]") then return false end
  local who = K.Short(sender)
  if not who or who == "" or who == K.Me() then return false end
  local f, n = {}, 0
  for part in (text .. K.SEP):gmatch("(.-)%" .. K.SEP) do
    n = n + 1
    if n > K.FIELDS then return false end
    f[n] = part
  end
  local kind = K.KINDS[f[1]]
  if not kind or f[2] ~= K.VERSION or not PlanId(f[3]) or not K.Roster()[who] then return false end
  if kind.sync then
    local sync = K.Sync()
    if not sync or f[3] ~= sync.id then return false end
    local member = false
    for _, name in ipairs(K.Members(sync)) do if name == who then member = true end end
    if not member then return false end
  end
  if K.Flooding(who) then return false end
  local got = kind.Read({ unpack(f, 4, n) })
  if not got then return false end
  got.plan = f[3]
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
  S = function(who, st) K.seen[who] = true; K.heard[who] = { state = st } end,
  L = function(who) K.heard[who] = K.heard[who] or {}; K.heard[who].left = true end,
  O = function(who, o) if o.owner == who then K.Offered(o) end end,
  A = function(who, a) K.AnswerHeard(who, a) end,
}


local function Answered()
  local sv = ns.GuideSaved()
  sv.groupAnswered = type(sv.groupAnswered) == "table" and sv.groupAnswered or {}
  return sv.groupAnswered
end
function K.Offered(o)
  if K.Status() ~= "online" or Answered()[o.plan] then return end
  local sync = K.Record()
  if sync and sync.id == o.plan then return end
  K.offer = o
  K.ShowOffer()
end
K.ANSWER_FRAME, K.ANSWER_COPIES, K.ANSWER_GAP = 55, 3, 0.1
K.answers = 0
function K.SayAnswer(plan, _, yes)
  plan = PlanId(plan)
  if not plan then return end
  K.answers = K.answers % 255 + 1
  local w = ns.NewWriter()
  w:u8(K.ANSWER_FRAME); w:u8(K.answers); w:u8(yes and 1 or 0); w:str(plan, K.PLAN)
  ns.SendFrame(w.bytes, K.ANSWER_COPIES, K.ANSWER_GAP, true)
end
ns.GroupOfferAnswer = K.SayAnswer

local OFFER_KIND = { quest = ns.Word("game.group-panel.offer.kind.quest"), route = ns.Word("game.group-panel.offer.kind.route"),
                     loop = ns.Word("game.group-panel.offer.kind.loop") }
function K.ShowOffer()
  local o = K.offer
  if not o or ns.InFight() then return end
  K.offer = nil
  local fill = { who = o.owner, kind = OFFER_KIND[o.kind] or ns.Word("game.group-panel.offer.kind.plan"), name = o.name }
  local function Answer(yes)
    Answered()[o.plan] = true
    ns.GroupOfferAnswer(o.plan, o.owner, yes)
    K.out.A = K.Write("A", o.plan, yes and "1" or "0")
    if yes then K.Making(o.plan, { o.owner }) end
  end
  K.asking = ns.UI.Ask({ title = ns.Word("game.group-panel.offer.title", fill), text = ns.Word("game.group-panel.offer.text", fill),
    keys = { { label = ns.Word("game.group-panel.offer.yes"), on = function() Answer(true) end },
             { label = ns.Word("game.group-panel.offer.no"), on = function() Answer(false) end } } })
end


local function MakingKept()
  local sv = ns.GuideSaved()
  return type(sv.groupMaking) == "table" and PlanId(sv.groupMaking.plan) and sv.groupMaking or nil
end
local MAKING_W, MAKING_PAD = 440, 14
function K.MakingWindow()
  if K.makingWin then return K.makingWin end
  local UI, C = ns.UI, ns.UI.C
  local f = UI.Panel(CreateFrame("Frame", "IndexOfAzerothGroupMaking", UIParent, "BackdropTemplate"))
  f:SetFrameStrata("DIALOG")
  f:SetPoint("CENTER", UIParent, "CENTER", 0, 220)
  f:SetWidth(MAKING_W)
  f:EnableMouse(true)
  f:Hide()
  f.title = UI.Text(f, "GameFontNormalLarge", C.gold)
  f.text = UI.Text(f, "GameFontHighlight", C.ivory)
  f.reload = UI.FlatButton(f, ns.Word("game.group-panel.making.reload"), 88)
  f.reload:SetScript("OnClick", function() ns.Reload() end)
  f.reload:SetScript("OnMouseDown", function() ns.ReloadPressed() end)
  f.close = UI.FlatButton(f, ns.Word("game.group-panel.making.close"), 88)
  f.close:SetScript("OnClick", function()
    ns.GuideSaved().groupMaking = nil
    f:Hide()
  end)
  K.makingWin = f
  return f
end
function K.ShowMaking(again)
  local m = MakingKept()
  if not m then return end
  local f = K.MakingWindow()
  local y = MAKING_PAD
  f.title:ClearAllPoints()
  f.title:SetPoint("TOPLEFT", f, "TOPLEFT", MAKING_PAD, -y)
  f.title:SetWidth(MAKING_W - 2 * MAKING_PAD)
  f.title:SetText(ns.Word("game.group-panel.making.title", { names = K.Names(m.names) }))
  y = y + math.ceil(f.title:GetStringHeight() or 16) + 8
  f.text:ClearAllPoints()
  f.text:SetPoint("TOPLEFT", f, "TOPLEFT", MAKING_PAD, -y)
  f.text:SetWidth(MAKING_W - 2 * MAKING_PAD)
  f.text:SetText(ns.Word(again and "game.group-panel.making.again" or "game.group-panel.making.text"))
  y = y + math.ceil(f.text:GetStringHeight() or 12) + 16
  y = y + ns.UI.LayKeys({ f.reload, f.close }, f, MAKING_PAD, y, MAKING_W - 2 * MAKING_PAD, 88, 6, 28) + 24
  f:SetHeight(y + MAKING_PAD)
  f:Show()
end
function K.Making(plan, names)
  plan = PlanId(plan)
  if not plan then return end
  local m = MakingKept()
  local list = (m and m.plan == plan) and m.names or {}
  for _, name in ipairs(names) do
    local seen = false
    for _, n in ipairs(list) do if n == name then seen = true end end
    if not seen then list[#list + 1] = name end
  end
  ns.GuideSaved().groupMaking = { plan = plan, names = list }
  K.ShowMaking(false)
end
function K.AnswerHeard(who, a)
  if a.yes and K.myOffer == a.plan then K.Making(a.plan, { who }) end
end
function K.MakingLoaded()
  local m = MakingKept()
  if not m then return end
  local record = K.Record()
  if record and record.id == m.plan then
    ns.GuideSaved().groupMaking = nil
  else
    K.ShowMaking(true)
  end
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
  for _, name in ipairs(type(o.waiting) == "table" and o.waiting or {}) do
    if roster[K.Short(name)] then any = true end
  end
  if not any or GetTime() - K.sent.offerAt < K.OFFER_EVERY then return end
  K.out.O = K.WriteOffer({ id = o.id, owner = K.Me(), kind = o.kind, name = o.name })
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
      local text = K.WriteState(sync.id, mine)
      if text ~= K.sent.text and text ~= K.out.S then K.out.S, K.changedAt = text, now end
      if K.replyAt and now >= K.replyAt then K.out.S, K.changedAt, K.replyAt = text, now - K.GATHER, nil end
    end
  end
  if now - K.sent.at < K.PACE then return end
  for _, kind in ipairs({ "L", "A", "O", "H", "S" }) do
    local text = K.out[kind]
    if text and (kind ~= "S" or now - (K.changedAt or 0) >= K.GATHER) then
      if K.Send(text) then
        K.out[kind], K.sent.at = nil, now
        if kind == "S" then K.sent.text = text end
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
  for _, name in ipairs(K.Members(sync)) do
    local unit = roster[name]
    local on = unit ~= nil and Plain(Call(UnitIsConnected, unit)) and true or false
    if unit and not K.seen[name] then K.seen[name], fresh = true, true end
    if on and K.online[name] == false then fresh = true end
    K.online[name] = unit and on or nil
  end
  if fresh then K.Ask(); K.sent.text = nil; K.ReplySoon() end
  K.Moved()
end
function K.Moved()
  if ns.GuideEvaluate then pcall(ns.GuideEvaluate) end
  if ns.CardRender then pcall(ns.CardRender) end
  if ns.GroupPanel then ns.GroupPanel.Render() end
end


function K.PanelMembers()
  local sync = K.Sync()
  if not sync then return {} end
  local roster, g = K.Roster(), ns.GuideInfo and ns.GuideInfo()
  local cur = g and g.cur and g.steps[g.cur]
  local _, myClass = Call(UnitClass, "player")
  local out = { { name = K.Me() or "?", class = Plain(myClass), you = true,
                  status = Plain(Call(UnitIsAFK, "player")) and "away" or K.Status(),
                  step = cur and ((cur.text ~= "" and cur.text) or cur.name), counts = cur and K.Counts(cur) or {} } }
  for _, name in ipairs(K.Members(sync)) do
    local unit = roster[name]
    if name ~= out[1].name and (unit or K.seen[name]) then
      local heard = K.heard[name] or {}
      local st = heard.state
      local class = unit and select(2, Call(UnitClass, unit))
      local m = { name = name, class = Plain(class), status = st and st.status or "online", step = st and st.label,
                  counts = st and st.counts or {} }
      if unit and Plain(Call(UnitIsAFK, unit)) then m.status = "away" end
      if not unit or heard.left then m.gone = "left"
      elseif not Plain(Call(UnitIsConnected, unit)) then m.gone = "offline" end
      out[#out + 1] = m
    end
  end
  return out
end

local function SaysDone(st, sid)
  if st.first == 0 or sid < st.first then return true end
  local k = sid - st.first
  return k >= 1 and k <= K.BITS and math.floor(st.bits / 2 ^ (k - 1)) % 2 == 1
end
local function MemberDone(s, sid, unit, st)
  local q = s.ids and s.ids[1]
  if q and s.kind == "T" then return not ns.MemberOnQuest(unit, q) end
  if q and s.kind == "P" and ns.MemberOnQuest(unit, q) then return true end
  return st == nil or SaysDone(st, sid)
end
function K.CountsOf(name, s)
  local sid, heard = tonumber(s and s.sid), K.heard[K.Short(name) or ""]
  local st = heard and not heard.left and heard.state
  if sid and st and st.first == sid and st.counts[1] then return st.counts end
  return nil
end
function K.WaitingFor(s)
  local sid, sync = tonumber(s and s.sid), K.Sync()
  if not (sid and sync and type(s.mb) == "table") then return {} end
  local me, taking, roster = K.Me(), {}, K.Roster()
  for _, name in ipairs(K.Members(sync)) do taking[name] = true end
  local mine, out, seen = false, {}, {}
  for _, name in ipairs(s.mb) do
    local short = K.Short(name)
    if short and short == me then
      mine = true
    elseif short and taking[short] and not seen[short] then
      seen[short] = true
      local unit, heard = roster[short], K.heard[short] or {}
      if unit and not heard.left and Plain(Call(UnitIsConnected, unit)) then
        local st = heard.state
        if not MemberDone(s, sid, unit, st) then
          out[#out + 1] = { name = short, counts = K.CountsOf(short, s) or {} }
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
  for _, m in ipairs(members) do if m.gone then gone[m.name] = true end end
  for _, h in ipairs(ns.GuideWaiting(g.cur)) do
    if type(h) == "table" and not gone[K.Short(h.name)] then list[#list + 1] = h end
  end
  return K.WaitingLine(list)
end


K.registered = Call(C_ChatInfo.RegisterAddonMessagePrefix, K.PREFIX)
ns.On("CHAT_MSG_ADDON", function(_, prefix, text, channel, sender)
  K.Hear(Plain(prefix), Plain(text), Plain(channel), Plain(sender))
end)
ns.On({ "GROUP_ROSTER_UPDATE", "GROUP_LEFT", "UNIT_CONNECTION" }, function() K.RosterChanged() end)
ns.On("PLAYER_FLAGS_CHANGED", function() if ns.GroupPanel then ns.GroupPanel.Render() end end)
ns.On("PLAYER_REGEN_ENABLED", function() K.ShowOffer() end)
ns.On("PLAYER_LOGIN", function()
  local record = K.Record()
  if K.Status() == "invisible" and record then K.Leave(record.id) end
  if K.Sync() then K.Ask(); K.ReplySoon() end
  K.RosterChanged()
  K.MakingLoaded()
end)
K.ticker = CreateFrame("Frame")
ns.OnTick(K.ticker, ns.Word("game.group-panel.chat-name"), 0.5, function() K.Tick() end)
