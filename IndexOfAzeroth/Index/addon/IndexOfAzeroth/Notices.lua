-- The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
local ADDON, ns = ...

local Plain, Call, PlainText, PlainNumber = ns.Plain, ns.Call, ns.PlainText, ns.PlainNumber
local Word = ns.Word

local N = {
  UNDER = 0.6,
  SAVE_FLOOR = 2000,
  LIVE = 600,
  MOST = 20,
  TEXT_MOST = 255,
  NAME_MOST = 48,
  CHANNEL_MOST = 32,
  LINKS_MOST = 4,
  WORDS_MOST = 60,
  HELD_MOST = 40,
  WHISPERED = 3600,
  RESEND = 10,
  FRAME = 57,
  SENT_MOST = 10,
  KINDS = { "lfm", "trade" },
  ROLES = { "tank", "healer", "damage" },
  ROLE_BIT = { tank = 1, healer = 2, damage = 4 },
}
ns.Notices = N

N.ROLE_WORDS = { tank = "tank", tanks = "tank", heal = "healer", heals = "healer", healz = "healer", healer = "healer",
                 healers = "healer", dps = "damage", dd = "damage", damage = "damage" }
N.SAYS = {
  sale = { { "wts" }, { "selling" }, { "for", "sale" } },
  notSale = { { "wtb" }, { "buying" }, { "www" }, { "com" } },
  each = { { "each" }, { "ea" }, { "apiece" }, { "a", "piece" }, { "per", "piece" }, { "per", "item" }, { "per", "unit" }, { "pc" } },
  lot = { { "for", "all" }, { "total" }, { "the", "lot" }, { "for", "the", "stack" }, { "per", "stack" }, { "a", "stack" },
          { "the", "stack" }, { "for", "everything" } },
  more = { { "looking", "for", "more" } },
  ask = { { "lf" }, { "need" } },
  seeking = { { "lfg" } },
}
for _, list in pairs(N.SAYS) do
  for i, words in ipairs(list) do list[i] = " " .. table.concat(words, " ") .. " " end
end
local SAYS = N.SAYS

N.COIN = { g = 10000, gold = 10000, s = 100, silver = 100, c = 1, copper = 1, k = 10000000 }

N.list = { lfm = {}, trade = {} }
N.n, N.unseen = 0, 0
N.held = {}
N.whisperedAt = -math.huge
N.dirty, N.sentAt = false, -math.huge

function N.On(kind)
  local sh = type(IndexOfAzerothShared) == "table" and IndexOfAzerothShared.notices
  return not (type(sh) == "table" and sh[kind] == false)
end


function N.Clean(text)
  local links, seen = {}, 0
  local base = text:sub(1, N.TEXT_MOST):gsub("|c%x%x%x%x%x%x%x%x", ""):gsub("|r", "")
  base = base:gsub("|Hitem:([%d:%-]*)|h.-|h", function(body)
    seen = seen + 1
    if seen <= N.LINKS_MOST then
      links[#links + 1] = body
      return " \1 "
    end
    return " "
  end)
  base = base:gsub("|H.-|h(.-)|h", "%1"):gsub("|T.-|t", " "):gsub("|A.-|a", " "):gsub("|", " "):lower()
  local words = " " .. base:gsub("'", ""):gsub("[%p%c]", function(c) return c == "\1" and c or " " end):gsub("%s+", " ") .. " "
  return base, words, links
end

function N.Price(s)
  s = s:gsub("(%d),(%d%d%d)", "%1%2")
  local total, last
  for at, num, coin, after in s:gmatch("()(%d+[%.,]?%d*)%s*(%a+)()") do
    local worth = N.COIN[coin]
    local v = worth and tonumber((num:gsub(",", ".")))
    if v then
      if total and not s:sub(last, at - 1):match("^%s*$") then break end
      total, last = (total or 0) + v * worth, after
    elseif total then
      break
    end
  end
  if total and total >= 1 and total < 1e11 then return math.floor(total + 0.5) end
end

local function Count(after, before)
  local n = after:match("^%s*x%s*(%d+)") or after:match("^%s*(%d+)%s*x%f[%A]") or before:match("(%d+)%s*x?%s*$")
  n = tonumber(n)
  if n and n >= 1 and n <= 1000 then return math.floor(n) end
end

local function HasAny(words, list)
  for _, w in ipairs(list) do if words:find(w, 1, true) then return true end end
  return false
end

function N.Offer(piece, before)
  local price = N.Price(piece)
  if not price then return nil end
  local words = " " .. piece:gsub("[%p%c]", " "):gsub("%s+", " ") .. " "
  local count = Count(piece, before)
  if HasAny(words, SAYS.each) or piece:find("/%s*ea") then return price, count or 1 end
  if count and count > 1 then return math.floor(price / count + 0.5), count end
  if HasAny(words, SAYS.lot) then return nil end
  return price, 1
end

function N.Sells(base, words)
  if not HasAny(words, SAYS.sale) or HasAny(words, SAYS.notSale) then return false end
  return not (base:find("$", 1, true) or base:find("\226\130\172", 1, true) or base:find("\194\163", 1, true))
end

local function HousePrice(body)
  local A = ns.Auction
  local id = tonumber(body:match("^(%d+)"))
  if not (A and A.TipPrice and id and id > 0) then return nil end
  local bonus = A.BonusText("item:" .. body) or ""
  local price = A.TipPrice(A.TipKey(id, bonus))
  if price and price > 0 then return id, bonus, price end
end

function N.ReadSale(base, words, links, seller, name, channel)
  if not N.Sells(base, words) then return end
  local starts, pos = {}, 1
  for i = 1, #links do
    starts[i] = base:find("\1", pos, true)
    if not starts[i] then return end
    pos = starts[i] + 1
  end
  local money = PlainNumber(Call(GetMoney))
  for i, body in ipairs(links) do
    local piece = base:sub(starts[i] + 1, (starts[i + 1] or #base + 1) - 1)
    local before = base:sub((starts[i - 1] or 0) + 1, starts[i] - 1)
    local price, units = N.Offer(piece, before)
    if not price and #links == 1 then price, units = N.Offer(base:sub(1, starts[1] - 1) .. " " .. piece, before) end
    local id, bonus, ah = HousePrice(body)
    if price and id and price <= ah * N.UNDER and (ah - price) * units >= N.SAVE_FLOOR and money and money >= price * units then
      N.Keep("trade", seller:lower() .. ":" .. id .. ":" .. bonus,
        { seller = seller, name = name, channel = channel, item = id, bonus = bonus, price = price, units = units, ah = ah,
          alert = true })
    end
  end
end

local byName
local function Named(s)
  return " " .. s:lower():gsub("'", ""):gsub("[%p%c]", " "):gsub("%s+", " "):gsub("^ ", ""):gsub(" $", "") .. " "
end
function N.Names()
  if byName then return byName end
  byName = {}
  for _, d in ipairs(ns.Dungeons or {}) do
    if d.kind == "dungeon" and type(d.name) == "string" then
      local seen = {}
      local function Add(p) if p ~= "  " and not seen[p] then seen[p] = true; byName[#byName + 1] = { p, d } end end
      Add(Named(d.name))
      Add(Named((d.name:gsub("^The ", ""))))
      for _, say in ipairs(type(d.says) == "table" and d.says or {}) do
        if type(say) == "string" then Add(" " .. say .. " ") end
      end
    end
  end
  table.sort(byName, function(a, b) return #a[1] > #b[1] end)
  return byName
end

function N.Dungeon(words)
  for _, e in ipairs(N.Names()) do
    if words:find(e[1], 1, true) then return e[2] end
  end
end

function N.Wants(words)
  local has, n = {}, 0
  for w in words:gmatch("%S+") do
    n = n + 1
    if n > N.WORDS_MOST then break end
    local r = N.ROLE_WORDS[w] or N.ROLE_WORDS[w:match("^%d*(%a+)$") or ""]
    if r then has[r] = true end
  end
  local out = {}
  for _, r in ipairs(N.ROLES) do if has[r] then out[#out + 1] = r end end
  return out, #out > 0
end

function N.MyRoles()
  local lfg = ns.Lfg
  local trees = lfg and lfg.Trees(PlainNumber(select(3, Call(UnitClass, "player"))) or 0)
  if not trees then return nil end
  local class, spec = {}, {}
  for _, roles in ipairs(trees) do
    for _, r in ipairs(type(roles) == "table" and roles or {}) do class[r] = true end
  end
  local tree = lfg.Tree()
  local mine = tree and type(trees[tree]) == "table" and trees[tree] or nil
  for _, r in ipairs(mine or {}) do spec[r] = true end
  if not mine then spec = class end
  local names = ns.Talents and ns.Talents().names or {}
  return class, spec, tree and names[tree] or nil
end

function N.Listed()
  if GetTime() - N.whisperedAt < N.WHISPERED then return true end
  local lfg = ns.Lfg
  local ok, s = pcall(lfg.QueueState)
  if not ok or type(s) ~= "table" then return false end
  for _, bit in ipairs({ lfg.Q.listed, lfg.Q.applied, lfg.Q.queued }) do
    if s.flags % (bit * 2) >= bit then return true end
  end
  return false
end

function N.ReadGroup(words, seller, name, channel)
  local more = words:find(" lf%d?m ") or HasAny(words, SAYS.more)
  if not more and not HasAny(words, SAYS.ask) then return end
  if not more and HasAny(words, SAYS.seeking) then return end
  if HasAny(words, SAYS.sale) or HasAny(words, SAYS.notSale) then return end
  local wants, named = N.Wants(words)
  if not more and not named then return end
  if not named then wants = { "tank", "healer", "damage" } end
  local d = N.Dungeon(words)
  local level, lv = PlainNumber(Call(UnitLevel, "player")), d and d.levels
  if not (level and type(lv) == "table" and lv[1] and lv[3] and level >= lv[1] and level <= lv[3]) then return end
  local class, spec, tree = N.MyRoles()
  if not class then return end
  local fill, could
  for _, r in ipairs(wants) do
    if spec[r] and not fill then fill = r end
    if class[r] and not could then could = r end
  end
  if not could then return end
  N.Keep("lfm", seller:lower() .. ":" .. d.key,
    { seller = seller, name = name, channel = channel, dungeon = d.key, dungeonName = d.name, wants = wants,
      role = fill or could, note = not fill and (tree or "") or nil, alert = N.Listed() })
end


function N.Keep(kind, key, fill)
  local list, now = N.list[kind], GetTime()
  for i, e in ipairs(list) do
    if e.key == key then
      for k, v in pairs(fill) do if k ~= "alert" then e[k] = v end end
      if kind == "lfm" and not fill.note then e.note = nil end
      if fill.alert and not e.alert then e.alert, e.seen, N.unseen = true, false, N.unseen + 1 end
      e.at = now
      table.remove(list, i)
      table.insert(list, 1, e)
      N.Changed()
      return e
    end
  end
  N.n = N.n % 65535 + 1
  fill.key, fill.kind, fill.at, fill.first, fill.n, fill.seen = key, kind, now, now, N.n, false
  fill.alert = fill.alert and true or false
  table.insert(list, 1, fill)
  if fill.alert then N.unseen = N.unseen + 1 end
  while #list > N.MOST do N.Drop(list, #list) end
  N.Changed()
  return fill
end

function N.Drop(list, i)
  local e = table.remove(list, i)
  if e and e.alert and not e.seen then N.unseen = math.max(0, N.unseen - 1) end
end

function N.Prune(now)
  now = now or GetTime()
  local gone = false
  for _, kind in ipairs(N.KINDS) do
    local list = N.list[kind]
    for i = #list, 1, -1 do
      if now - list[i].at > N.LIVE then N.Drop(list, i); gone = true end
    end
  end
  if gone then N.Changed() end
end

function N.Count() return #N.list.lfm + #N.list.trade end

function N.Changed()
  N.dirty = true
  if ns.ShowNoticeKey then ns.ShowNoticeKey(N.Count() > 0, N.unseen > 0) end
  if N.win and N.win:IsShown() then N.Render() end
end

function N.Seen()
  for _, kind in ipairs(N.KINDS) do
    for _, e in ipairs(N.list[kind]) do e.seen = true end
  end
  N.unseen = 0
  N.Changed()
end


function N.Heard(_, text, sender, _, channelName, _, _, _, _, baseName)
  local trade, lfm = N.On("trade"), N.On("lfm")
  if not (trade or lfm) then return end
  text, sender = PlainText(text), PlainText(sender)
  if not text or not sender then return end
  local link = trade and text:find("|Hitem:", 1, true)
  local ask = lfm and (text:find("[Ll][Ff]") or text:find("[Nn][Ee][Ee][Dd]") or text:find("[Ll][Oo][Oo][Kk][Ii][Nn][Gg]"))
  if not (link or ask) then return end
  if #sender > N.NAME_MOST or sender:find("[|%s%c]") then return end
  local name = sender:match("^[^%-]+") or sender
  if name == PlainText(Call(UnitName, "player")) then return end
  local channel = PlainText(baseName) or (PlainText(channelName) or ""):gsub("^%d+%.%s*", "")
  channel = channel:gsub("[|%c]", ""):sub(1, N.CHANNEL_MOST)
  if ns.InFight() then
    if #N.held >= N.HELD_MOST then table.remove(N.held, 1) end
    N.held[#N.held + 1] = { text, sender, name, channel }
    return
  end
  N.Read(text, sender, name, channel)
end

function N.Read(text, sender, name, channel)
  local base, words, links = N.Clean(text)
  if #links > 0 and N.On("trade") then N.ReadSale(base, words, links, sender, name, channel) end
  if N.On("lfm") then N.ReadGroup(words, sender, name, channel) end
end

function N.ReadHeld()
  local held = N.held
  N.held = {}
  for _, h in ipairs(held) do
    local ok, err = pcall(N.Read, h[1], h[2], h[3], h[4])
    if not ok then ns.Report("notices", err) end
  end
end

ns.On("CHAT_MSG_CHANNEL", function(...)
  local ok, err = pcall(N.Heard, ...)
  if not ok then ns.Report("notices", err) end
end)
ns.On("PLAYER_REGEN_ENABLED", N.ReadHeld)

local clock = CreateFrame("Frame")
ns.OnTick(clock, "notices", 1, function()
  if N.Count() == 0 then return end
  N.Prune()
  if N.win and N.win:IsShown() then N.Render() end
end)


local ROLE_WORDS = { tank = "game.notices.role.tank", healer = "game.notices.role.healer", damage = "game.notices.role.damage" }
local function RoleWord(r) return Word(ROLE_WORDS[r]) end

local function ItemNames(id)
  local name, link = Call(GetItemInfo, id)
  name, link = PlainText(name), PlainText(link)
  if not name then
    name = PlainText(Call(C_Item and C_Item.GetItemNameByID, id))
    Call(C_Item and C_Item.RequestLoadItemDataByID, id)
  end
  return name, link
end

function N.WhisperLine(e)
  if e.kind == "trade" then
    local name, link = ItemNames(e.item)
    return (link or name) and Word("game.notices.whisper.trade", { item = link or name }) or nil
  end
  return Word("game.notices.whisper.lfm", { dungeon = e.dungeonName, role = RoleWord(e.role) })
end

function N.Whisper(e)
  if Plain(Call(C_ChatInfo and C_ChatInfo.InChatMessagingLockdown)) then return ns.Print(Word("game.notices.whisper.held")) end
  local line = N.WhisperLine(e)
  if not line then return end
  local send = (C_ChatInfo and C_ChatInfo.SendChatMessage) or SendChatMessage
  if not (send and pcall(send, line, "WHISPER", nil, e.seller)) then return ns.Print(Word("game.notices.whisper.failed")) end
  e.whispered = true
  if e.kind == "lfm" then N.whisperedAt = GetTime() end
  ns.Print(Word("game.notices.whisper.sent", { seller = e.name }))
end


local UI = ns.UI
local C = UI.C
local WIDE, PAD, ROW_H, HEAD_H, VIEW_MOST = 380, 10, 58, 20, 440
local GROUP_ICON = "Interface\\Icons\\INV_Misc_GroupNeedMore"
local NO_ICON = "Interface\\Icons\\INV_Misc_QuestionMark"

function N.Age(s)
  s = math.max(0, math.floor(s))
  if s < 60 then return Word("game.notices.age.seconds", { n = s }) end
  return Word("game.notices.age.minutes", { n = math.floor(s / 60) })
end

function N.RolesWords(roles)
  local out
  for i, r in ipairs(roles) do
    if i == 1 then out = RoleWord(r)
    elseif i < #roles then out = out .. ", " .. RoleWord(r)
    else out = Word("game.notices.roles.or", { roles = out, role = RoleWord(r) }) end
  end
  return out or ""
end

function N.Lines(e, now)
  local from = Word(e.kind == "trade" and "game.notices.trade.from" or "game.notices.lfm.from",
    { seller = e.name, channel = e.channel ~= "" and e.channel or "?", age = N.Age(now - e.at) })
  if e.kind == "trade" then
    local name = ItemNames(e.item)
    local detail = e.units > 1
      and Word("game.notices.trade.lot", { n = e.units, total = ns.Coins(e.price * e.units), price = ns.Coins(e.price), ah = ns.Coins(e.ah) })
      or Word("game.notices.trade.each", { price = ns.Coins(e.price), ah = ns.Coins(e.ah) })
    return name or ("#" .. e.item), detail, from
  end
  local detail = e.note and Word("game.notices.lfm.note", { role = RoleWord(e.role), spec = e.note ~= "" and e.note or "?" })
    or Word("game.notices.lfm.wants", { roles = N.RolesWords(e.wants) })
  return e.dungeonName, detail, from
end

local function MakeRow(parent)
  local r = CreateFrame("Frame", nil, parent)
  r:SetHeight(ROW_H)
  r.icon = r:CreateTexture(nil, "ARTWORK")
  r.icon:SetSize(18, 18)
  r.icon:SetPoint("TOPLEFT", 0, -2)
  r.what = UI.Text(r, "GameFontNormal", C.gold)
  r.what:SetPoint("TOPLEFT", 24, -2)
  r.what:SetPoint("RIGHT", r, "RIGHT", -80, 0)
  r.what:SetWordWrap(false)
  r.detail = UI.Text(r, "GameFontHighlightSmall", C.ivory)
  r.detail:SetPoint("TOPLEFT", r.what, "BOTTOMLEFT", 0, -3)
  r.detail:SetPoint("RIGHT", r, "RIGHT", -80, 0)
  r.from = UI.Text(r, "GameFontHighlightSmall", C.muted)
  r.from:SetPoint("TOPLEFT", r.detail, "BOTTOMLEFT", 0, -3)
  r.from:SetPoint("RIGHT", r, "RIGHT", -80, 0)
  r.from:SetWordWrap(false)
  r.whisper = UI.FlatButton(r, Word("game.notices.whisper"), 72, function(self) if self.entry then N.Whisper(self.entry) end end)
  r.whisper:SetHeight(20)
  r.whisper:SetPoint("TOPRIGHT", 0, -2)
  r.whisper:HookScript("OnEnter", function(self)
    local line = self.entry and N.WhisperLine(self.entry)
    if not line then return end
    GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
    GameTooltip:AddLine(Word("game.notices.whisper.tip", { seller = self.entry.name }), C.muted[1], C.muted[2], C.muted[3])
    GameTooltip:AddLine(line, C.ivory[1], C.ivory[2], C.ivory[3], true)
    GameTooltip:Show()
  end)
  r.whisper:HookScript("OnLeave", function() GameTooltip:Hide() end)
  return r
end

function N.Make()
  if N.win then return N.win end
  local win = CreateFrame("Frame", "IndexOfAzerothNotices", UIParent, "BackdropTemplate")
  UI.Panel(win)
  win:SetSize(WIDE, 120)
  win:SetFrameStrata("DIALOG")
  win:SetClampedToScreen(true)
  win:EnableMouse(true)
  win:Hide()
  tinsert(UISpecialFrames, "IndexOfAzerothNotices")
  win.title = UI.Text(win, "GameFontNormalLarge", C.gold)
  win.title:SetPoint("TOPLEFT", PAD, -PAD)
  win.title:SetText(Word("game.notices.title"))
  win.close = UI.FlatButton(win, Word("game.notices.close"), 60, function() win:Hide() end)
  win.close:SetHeight(20)
  win.close:SetPoint("TOPRIGHT", -8, -8)
  win.scroll = UI.Scroller(win)
  win.scroll:SetPoint("TOPLEFT", PAD, -38)
  win.scroll:SetWidth(WIDE - 2 * PAD)
  win.scroll.child:SetWidth(WIDE - 2 * PAD)
  win.heads, win.empties = {}, {}
  for _, kind in ipairs(N.KINDS) do
    win.heads[kind] = UI.Text(win.scroll.child, "GameFontNormal", C.cyan)
    win.heads[kind]:SetText(Word(kind == "trade" and "game.notices.trades" or "game.notices.lfm"))
    win.empties[kind] = UI.Text(win.scroll.child, "GameFontHighlightSmall", C.muted)
    win.empties[kind]:SetText(Word("game.notices.empty"))
  end
  win.Row, win.Rest = UI.Rows(function() return MakeRow(win.scroll.child) end)
  N.win = win
  return win
end

function N.Place()
  local win, b = N.win, IndexOfAzerothButton
  if not (win and b) then return end
  local x, y = b:GetCenter()
  local w, h = UIParent:GetWidth(), UIParent:GetHeight()
  win:ClearAllPoints()
  local side = (x or 0) < w / 2 and "LEFT" or "RIGHT"
  if (y or h) < h * 2 / 3 then
    win:SetPoint("BOTTOM" .. side, b, "TOP" .. side, 0, 4)
  else
    win:SetPoint("TOP" .. side, b, "BOTTOM" .. side, 0, -4)
  end
end

function N.Render()
  local win = N.Make()
  local now, y, stops, n = GetTime(), 0, {}, 0
  local child = win.scroll.child
  for _, kind in ipairs(N.KINDS) do
    local head, empty, list = win.heads[kind], win.empties[kind], N.list[kind]
    head:ClearAllPoints()
    head:SetPoint("TOPLEFT", child, "TOPLEFT", 0, -y)
    stops[#stops + 1] = y
    y = y + HEAD_H
    empty:SetShown(#list == 0)
    if #list == 0 then
      empty:ClearAllPoints()
      empty:SetPoint("TOPLEFT", child, "TOPLEFT", 0, -y)
      y = y + HEAD_H
    end
    for _, e in ipairs(list) do
      n = n + 1
      local r = win.Row(n)
      r:ClearAllPoints()
      r:SetPoint("TOPLEFT", child, "TOPLEFT", 0, -y)
      r:SetPoint("RIGHT", child, "RIGHT", -6, 0)
      local what, detail, from = N.Lines(e, now)
      r.what:SetText(what)
      r.detail:SetText(detail)
      r.from:SetText(from)
      local icon = e.kind == "trade" and Plain(Call(C_Item and C_Item.GetItemIconByID, e.item)) or nil
      r.icon:SetTexture(e.kind == "trade" and (icon or NO_ICON) or GROUP_ICON)
      r.whisper.entry = e
      local wrapped = math.max(0, (PlainNumber(Call(r.detail.GetStringHeight, r.detail)) or 12) - 12)
      r:SetHeight(ROW_H + wrapped)
      stops[#stops + 1] = y
      y = y + ROW_H + wrapped
    end
  end
  win.Rest(n)
  stops[#stops + 1] = y
  local view = math.min(y, VIEW_MOST)
  win.scroll:SetHeight(view)
  win.scroll:Fit(y, stops, VIEW_MOST)
  win:SetHeight(38 + view + PAD)
end

function N.Toggle()
  local win = N.Make()
  if win:IsShown() then return win:Hide() end
  N.Render()
  N.Place()
  win:Show()
  N.Seen()
end

function N.Tip()
  GameTooltip:AddLine(Word("game.notices.key.click"), 0.6, 0.6, 0.6, true)
  if N.unseen > 0 then GameTooltip:AddLine(ns.Count("game.notices.key.new", N.unseen), C.gold[1], C.gold[2], C.gold[3]) end
end


local function WriteEntry(w, e)
  w:u8(e.kind == "trade" and 1 or 2)
  w:u8((e.alert and 1 or 0) + (e.seen and 2 or 0) + (e.note and 4 or 0))
  w:u16(e.n)
  w:str(e.name, 24)
  w:str(e.channel, 24)
  if e.kind == "trade" then
    w:var(e.item); w:str(e.bonus or "", 40); w:var(e.price); w:var(e.ah); w:u16(e.units)
  else
    local wants = 0
    for _, r in ipairs(e.wants) do wants = wants + N.ROLE_BIT[r] end
    w:str(e.dungeon, 40); w:u8(wants); w:u8(N.ROLE_BIT[e.role] or 0); w:str(e.note or "", 32)
  end
end

function N.Encode()
  local all = {}
  for _, kind in ipairs(N.KINDS) do
    for _, e in ipairs(N.list[kind]) do all[#all + 1] = e end
  end
  table.sort(all, function(a, b) return a.at > b.at end)
  while #all > N.SENT_MOST do table.remove(all) end
  local w = ns.NewWriter()
  w:u8(N.FRAME)
  local n = ns.WriteFitting(w, all, WriteEntry, ns.MAX_PAYLOAD - 2 * N.SENT_MOST)
  local part, now = #w.bytes, GetTime()
  for i = 1, n do w:u16(math.min(65534, now - all[i].at)) end
  N.dirty, N.sentAt = false, now
  return w.bytes, part
end
ns.EncodeNotices = N.Encode

function N.Due()
  return N.dirty or (N.Count() > 0 and GetTime() - N.sentAt >= N.RESEND)
end
