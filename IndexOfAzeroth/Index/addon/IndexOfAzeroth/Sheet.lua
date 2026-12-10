-- The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
local ADDON, ns = ...
local Plain, Call, PlainText, PlainNumber = ns.Plain, ns.Call, ns.PlainText, ns.PlainNumber

local SHEET_FRAME = 54
local READ_EVERY, AGAIN_EVERY, FLOOR = 60, 300, 60
local GEAR, TALENT, NUMBER, WORDS = 1, 2, 3, 4
local SLOTS, GEMS_MOST, WORDS_MOST, RANKS_MOST = 19, 4, 40, 10
local TALENTS_MOST, STATS_MOST = 300, 400
local S = { SHEET_FRAME = SHEET_FRAME, READ_EVERY = READ_EVERY, AGAIN_EVERY = AGAIN_EVERY, FLOOR = FLOOR }
ns.Sheet = S

local statIDs
function S.StatIDs()
  if statIDs then return statIDs end
  local ids, seen = {}, {}
  local cats = Plain(Call(GetStatisticsCategoryList))
  for _, cat in ipairs(type(cats) == "table" and cats or {}) do
    cat = PlainNumber(cat)
    for i = 1, cat and PlainNumber(Call(GetCategoryNumAchievements, cat)) or 0 do
      local id = PlainNumber((Call(GetAchievementInfo, cat, i)))
      if id and not seen[id] then seen[id], ids[#ids + 1] = true, id end
    end
  end
  table.sort(ids)
  if #ids > 0 then statIDs = ids end
  return ids
end

local COIN = { Gold = 10000, Silver = 100, Copper = 1 }

function S.Value(v)
  v = Plain(v)
  if type(v) == "number" then return v == v and math.floor(v) or nil end
  if type(v) ~= "string" then return nil end
  local s = v:gsub("^%s+", ""):gsub("%s+$", "")
  if s == "" or s:find("^%-%-") then return nil end
  if s:find("|T") then
    local copper, found = 0, false
    for n, tex in s:gmatch("([%d,]+)%s*|T([^|]*)|t") do
      local coin = tex:match("(%a+)Icon")
      local each = coin and COIN[coin]
      if each then copper, found = copper + (tonumber((n:gsub(",", ""))) or 0) * each, true end
    end
    if found then return copper end
  end
  local digits = s:gsub("[,%s]", "")
  if digits:find("^%d+$") then return tonumber(digits) end
  return s
end

function S.Read()
  local out = {}
  for slot = 1, SLOTS do
    local f = ns.ItemLinkFields(Call(GetInventoryItemLink, "player", slot))
    if f then
      local gems = {}
      for k = 3, 2 + GEMS_MOST do
        if (f[k] or 0) > 0 then gems[#gems + 1] = f[k] end
      end
      if (f[2] or 0) > 0 or #gems > 0 then out[#out + 1] = { GEAR, slot, math.max(0, f[2] or 0), gems } end
    end
  end
  local ok, talents = pcall(ns.Talents)
  local ranks = ok and type(talents) == "table" and type(talents.ranks) == "table" and talents.ranks or {}
  local nodes = {}
  for node in pairs(ranks) do nodes[#nodes + 1] = node end
  table.sort(nodes)
  for i = 1, math.min(#nodes, TALENTS_MOST) do
    out[#out + 1] = { TALENT, nodes[i], math.min(RANKS_MOST, ranks[nodes[i]]) }
  end
  local stats = 0
  for _, id in ipairs(S.StatIDs()) do
    if stats >= STATS_MOST then break end
    local v = S.Value(Call(GetStatistic, id))
    if v ~= nil and v ~= 0 then
      stats = stats + 1
      out[#out + 1] = { type(v) == "number" and NUMBER or WORDS, id, v }
    end
  end
  return out
end

local function WriteEntry(w, e)
  w:u8(e[1])
  if e[1] == GEAR then
    w:u8(e[2]); w:var(e[3]); w:u8(#e[4])
    for _, g in ipairs(e[4]) do w:var(g) end
  elseif e[1] == TALENT then
    w:var(e[2]); w:u8(e[3])
  elseif e[1] == NUMBER then
    w:var(e[2]); w:var(e[3])
  else
    w:var(e[2]); w:str(e[3], WORDS_MOST)
  end
end

local pager = ns.Pager({ type = SHEET_FRAME, head = 1, every = AGAIN_EVERY,
                         writeHead = function(w, page) w:u8(#page) end, entry = WriteEntry })
local readAt, dirty, sentAt = -math.huge, true, GetTime()
S.pager = pager

function S.Build(force)
  readAt, dirty = GetTime(), false
  local entries = S.Read()
  local said, w = {}, ns.NewWriter()
  for i, e in ipairs(entries) do
    wipe(w.bytes)
    WriteEntry(w, e)
    said[i] = string.char(unpack(w.bytes))
  end
  pager.Offer(entries, table.concat(said), force)
end
pager.refill = S.Build

function ns.SheetIdle()
  if dirty or GetTime() - readAt >= READ_EVERY then
    local ok, err = pcall(S.Build, false)
    if not ok then ns.Report(ns.Word("game.chat.sheet.name"), err) end
  end
  return pager.Pending()
end

function ns.SheetDue()
  return ns.SheetIdle() and GetTime() - sentAt >= FLOOR
end

function ns.NextSheetFrame()
  local bytes = pager.Next()
  if bytes then sentAt = GetTime() end
  return bytes
end

ns.commands = ns.commands or {}
ns.commands.sheet = function()
  local counts = { 0, 0, 0, 0 }
  for _, e in ipairs(S.Read()) do counts[e[1]] = counts[e[1]] + 1 end
  local roster = ns.EncodeRoster()
  local guild = PlainText(Call(GetGuildInfo, "player"))
  ns.Print(guild and ns.Word("game.chat.sheet.guild", { guild = guild }) or ns.Word("game.chat.sheet.no-guild"))
  ns.Print(ns.Word(Plain(Call(UnitIsAFK, "player")) and "game.chat.sheet.afk.yes" or "game.chat.sheet.afk.no"))
  ns.Print(ns.Word("game.chat.sheet.group", { count = roster[2] or 0 }))
  ns.Print(ns.Word("game.chat.sheet.sheet", { stats = counts[NUMBER] + counts[WORDS], listed = #S.StatIDs(),
    talents = counts[TALENT], slots = counts[GEAR] }))
end

ns.On({ "PLAYER_EQUIPMENT_CHANGED", "TRAIT_CONFIG_UPDATED", "PLAYER_TALENT_UPDATE", "CHARACTER_POINTS_CHANGED" },
      function() dirty = true end)
