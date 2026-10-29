-- Ramène toute ligne au format commun (contracts/logs/log_record.schema.json) et masque les données sensibles.
local JAVA = { ["flink-jobmanager"]=true, ["flink-taskmanager"]=true, ["flink-submit"]=true, ["kafka-connect"]=true }
local PHP = { catalog=true }
local TS = { frontend=true }
local LEVELS = { trace="debug", debug="debug", info="info", log="info", notice="info", statement="info",
                 warn="warning", warning="warning", error="error", fatal="critical", panic="critical", critical="critical" }

local function mask(s)
  if type(s) ~= "string" then return s end
  s = s:gsub("[%w%._%%+-]+@[%w%.-]+%.%a%a+", function(m) if m:match("@watchstore%.local$") then return m end return "***@***" end)
  s = s:gsub("[Bb]earer%s+[%w%._~+/=-]+", "Bearer ***")
  s = s:gsub("eyJ[%w_-]+%.[%w_-]+%.[%w_-]+", "***jwt***")
  s = s:gsub("%d%d%d%d[ -]?%d%d%d%d[ -]?%d%d%d%d[ -]?%d%d%d%d", "***carte***")
  return s
end

function normalize(tag, ts, record)
  -- service : nom du conteneur docker compose ("/watchstore-orders-1" -> "orders")
  local name = record["container_name"] or ""
  local svc = name:gsub("^/", ""):gsub("^watchstore%-", ""):gsub("%-%d+$", "")
  record["service"] = record["service"] or svc
  if not record["language"] then
    if JAVA[record["service"]] then record["language"] = "java"
    elseif PHP[record["service"]] then record["language"] = "php"
    elseif TS[record["service"]] then record["language"] = "typescript"
    else record["language"] = "infra" end
  end
  record["level"] = LEVELS[string.lower(record["level"] or "info")] or "info"
  record["category"] = record["category"] or "app"
  record["msg"] = mask(record["msg"] or record["log"])
  record["log"] = nil
  for _, k in ipairs({"path", "exception"}) do record[k] = mask(record[k]) end
  return 2, ts, record
end
