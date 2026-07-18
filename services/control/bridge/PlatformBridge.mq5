//+------------------------------------------------------------------+
//|                                              PlatformBridge.mq5   |
//|   Мост между Python (Platform Control Engine) и графиком MT5.     |
//|   Читает JSON-команды из общей папки Files\platform_bridge\in,    |
//|   исполняет рисование/навигацию, кладёт ответ в ...\out.         |
//|                                                                  |
//|   Установка (делается пользователем один раз):                   |
//|   1) Скопировать файл в MQL5\Experts, открыть в MetaEditor, F7.  |
//|   2) Перетащить советник на нужный график.                       |
//|   3) Включить «Algo Trading» (зелёная кнопка на панели).         |
//|   4) В окне советника — вкладка «Общие»: разрешить.              |
//|   Торговых функций здесь НЕТ — только графика (безопасно).       |
//+------------------------------------------------------------------+
#property strict
#property description "Platform Control Engine bridge (drawing/navigation only, no trading)"

input int PollMs = 200;   // период опроса очереди команд

string g_in  = "platform_bridge\\in\\";
string g_out = "platform_bridge\\out\\";
string g_last = "";  // имя последнего созданного объекта (для «продли/покрась/удали последний»)

//+------------------------------------------------------------------+
int OnInit()
  {
   EventSetMillisecondTimer(PollMs);
   Print("PlatformBridge запущен. Очередь: Common\\Files\\platform_bridge");
   return(INIT_SUCCEEDED);
  }

void OnDeinit(const int reason) { EventKillTimer(); }

//+------------------------------------------------------------------+
//| Опрос очереди: каждый *.req исполняем и отвечаем *.res            |
//+------------------------------------------------------------------+
void OnTimer()
  {
   string file;
   long   handle = FileFindFirst(g_in + "*.req", file, FILE_COMMON);
   if(handle == INVALID_HANDLE)
      return;
   do
     {
      string path = g_in + file;
      string content = ReadAll(path);
      FileDelete(path, FILE_COMMON);
      if(content == "")
         continue;

      string id  = JsonStr(content, "id");
      string op  = JsonStr(content, "op");
      string err = "";
      bool ok = Execute(op, content, err);

      string res = "{\"id\":\"" + id + "\",\"ok\":" + (ok ? "true" : "false") +
                   ",\"error\":\"" + Escape(err) + "\",\"data\":{}}";
      WriteAtomic(g_out + id + ".res", res);
     }
   while(FileFindNext(handle, file));
   FileFindClose(handle);
  }

//+------------------------------------------------------------------+
//| Диспетчер операций                                               |
//+------------------------------------------------------------------+
bool Execute(string op, string body, string &err)
  {
   if(op == "ping")
      return true;
   if(op == "chart_symbol")
      return ChartSetSymbolPeriod(0, JsonStr(body,"symbol"), (ENUM_TIMEFRAMES)Period());
   if(op == "chart_timeframe")
      return ChartSetSymbolPeriod(0, Symbol(), StrToTF(JsonStr(body,"timeframe")));
   if(op == "zoom_in")
     {
      long s = 0;
      ChartGetInteger(0, CHART_SCALE, 0, s);
      return ChartSetInteger(0, CHART_SCALE, (long)MathMin(5, (int)s + 1));
     }
   if(op == "zoom_out")
     {
      long s = 0;
      ChartGetInteger(0, CHART_SCALE, 0, s);
      return ChartSetInteger(0, CHART_SCALE, (long)MathMax(0, (int)s - 1));
     }
   if(op == "screenshot")
      return ChartScreenShot(0, "platform_bridge_shot.png", 1280, 720);
   if(op == "draw_hline")       return DrawHLine(body, err);
   if(op == "draw_vline")       return DrawVLine(body, err);
   if(op == "draw_trendline")   return DrawTrend(body, false, err);
   if(op == "draw_ray")         return DrawTrend(body, true, err);
   if(op == "draw_rect")        return DrawRect(body, "", err);
   if(op == "draw_zone")        return DrawRect(body, JsonStr(body,"label"), err);
   if(op == "draw_fib")         return DrawFib(body, err);
   if(op == "draw_text")        return DrawText(body, err);
   if(op == "object_delete")    return DeleteObjects(body);
   if(op == "object_color")     return ColorLast(body, err);
   if(op == "object_extend")    return ExtendLast(err);
   if(op == "object_list")      return true; // список отдаётся отдельной сборкой (не в MVP)
   err = "неизвестная операция: " + op;
   return false;
  }

// Перекрасить последний созданный объект
bool ColorLast(string body, string &err)
  {
   if(g_last == "" || ObjectFind(0, g_last) < 0) { err = "нет последнего объекта"; return false; }
   color c = clrRed;
   string want = JsonStr(body, "color");
   if(want != "") { color parsed = StringToColor(want); if(parsed != CLR_NONE) c = parsed; }
   return ObjectSetInteger(0, g_last, OBJPROP_COLOR, (long)c);
  }

// Продлить последний объект вправо (луч)
bool ExtendLast(string &err)
  {
   if(g_last == "" || ObjectFind(0, g_last) < 0) { err = "нет последнего объекта"; return false; }
   long type = ObjectGetInteger(0, g_last, OBJPROP_TYPE);
   if(type == OBJ_TREND || type == OBJ_CHANNEL || type == OBJ_RAY)
      return ObjectSetInteger(0, g_last, OBJPROP_RAY_RIGHT, 1);
   err = "последний объект нельзя продлить";
   return false;
  }

//+------------------------------------------------------------------+
//| Рисующие помощники                                               |
//+------------------------------------------------------------------+
string NewName(string prefix)
  {
   g_last = prefix + "_" + IntegerToString(GetTickCount());
   return g_last;
  }

bool DrawHLine(string body, string &err)
  {
   double price = JsonNum(body, "price");
   string name = NewName("PCE_H");
   if(!ObjectCreate(0, name, OBJ_HLINE, 0, 0, price)) { err="ObjectCreate HLINE"; return false; }
   ApplyColor(name, JsonStr(body,"color"), clrDodgerBlue);
   return true;
  }

bool DrawVLine(string body, string &err)
  {
   datetime t = TimeCurrent();
   string name = NewName("PCE_V");
   if(!ObjectCreate(0, name, OBJ_VLINE, 0, t, 0)) { err="ObjectCreate VLINE"; return false; }
   ApplyColor(name, JsonStr(body,"color"), clrGray);
   return true;
  }

bool DrawTrend(string body, bool ray, string &err)
  {
   double p1 = JsonNum(body,"price"), p2 = JsonNum(body,"price2");
   datetime t2 = TimeCurrent();
   datetime t1 = t2 - PeriodSeconds() * 30;
   string name = NewName(ray ? "PCE_RAY" : "PCE_T");
   if(!ObjectCreate(0, name, OBJ_TREND, 0, t1, p1, t2, p2)) { err="ObjectCreate TREND"; return false; }
   ObjectSetInteger(0, name, OBJPROP_RAY_RIGHT, ray ? 1 : 0);
   ApplyColor(name, JsonStr(body,"color"), clrOrange);
   return true;
  }

bool DrawRect(string body, string label, string &err)
  {
   double p1 = JsonNum(body,"price"), p2 = JsonNum(body,"price2");
   if(p2 == 0) p2 = p1; // зона одной ценой — тонкая полоса вокруг
   datetime t2 = TimeCurrent();
   datetime t1 = t2 - PeriodSeconds() * 20;
   string name = NewName("PCE_R");
   if(!ObjectCreate(0, name, OBJ_RECTANGLE, 0, t1, p1, t2, p2)) { err="ObjectCreate RECT"; return false; }
   ObjectSetInteger(0, name, OBJPROP_FILL, 1);
   ApplyColor(name, JsonStr(body,"color"), clrSlateGray);
   if(label != "")
     {
      string ln = NewName("PCE_L");
      ObjectCreate(0, ln, OBJ_TEXT, 0, t1, MathMax(p1, p2));
      ObjectSetString(0, ln, OBJPROP_TEXT, label);
      ApplyColor(ln, JsonStr(body,"color"), clrWhite);
     }
   return true;
  }

bool DrawFib(string body, string &err)
  {
   double p1 = JsonNum(body,"price"), p2 = JsonNum(body,"price2");
   datetime t2 = TimeCurrent();
   datetime t1 = t2 - PeriodSeconds() * 30;
   string name = NewName("PCE_F");
   if(!ObjectCreate(0, name, OBJ_FIBO, 0, t1, p1, t2, p2)) { err="ObjectCreate FIBO"; return false; }
   ApplyColor(name, JsonStr(body,"color"), clrGold);
   return true;
  }

bool DrawText(string body, string &err)
  {
   double price = JsonNum(body,"price");
   string name = NewName("PCE_TXT");
   if(!ObjectCreate(0, name, OBJ_TEXT, 0, TimeCurrent(), price)) { err="ObjectCreate TEXT"; return false; }
   ObjectSetString(0, name, OBJPROP_TEXT, JsonStr(body,"text"));
   ApplyColor(name, JsonStr(body,"color"), clrWhite);
   return true;
  }

bool DeleteObjects(string body)
  {
   string target = JsonStr(body, "target");
   if(target == "last")
     {
      if(g_last != "" && ObjectFind(0, g_last) >= 0) ObjectDelete(0, g_last);
      g_last = "";
      return true;
     }
   string kind = JsonStr(body, "object_kind");
   if(kind == "")
     {
      ObjectsDeleteAll(0, "PCE_");
      g_last = "";
      return true;
     }
   string prefix = (kind == "trendline") ? "PCE_T" : "PCE_H";
   ObjectsDeleteAll(0, prefix);
   return true;
  }

void ApplyColor(string name, string want, color fallback)
  {
   color c = fallback;
   if(want != "")
     {
      color parsed = StringToColor(want);
      if(parsed != CLR_NONE) c = parsed;
     }
   ObjectSetInteger(0, name, OBJPROP_COLOR, (long)c);
   ObjectSetInteger(0, name, OBJPROP_WIDTH, 2);
  }

ENUM_TIMEFRAMES StrToTF(string tf)
  {
   if(tf == "M15") return PERIOD_M15;
   if(tf == "H1")  return PERIOD_H1;
   if(tf == "H4")  return PERIOD_H4;
   if(tf == "D1")  return PERIOD_D1;
   return (ENUM_TIMEFRAMES)Period();
  }

//+------------------------------------------------------------------+
//| Минимальный разбор плоского JSON (значения без вложенности)      |
//+------------------------------------------------------------------+
string ReadAll(string path)
  {
   int h = FileOpen(path, FILE_READ|FILE_TXT|FILE_ANSI|FILE_COMMON);
   if(h == INVALID_HANDLE) return "";
   string s = "";
   while(!FileIsEnding(h)) s += FileReadString(h);
   FileClose(h);
   return s;
  }

void WriteAtomic(string path, string content)
  {
   string tmp = path + ".tmp";
   int h = FileOpen(tmp, FILE_WRITE|FILE_TXT|FILE_ANSI|FILE_COMMON);
   if(h == INVALID_HANDLE) return;
   FileWriteString(h, content);
   FileClose(h);
   FileMove(tmp, FILE_COMMON, path, FILE_COMMON|FILE_REWRITE);
  }

string JsonStr(string body, string key)
  {
   string pat = "\"" + key + "\"";
   int k = StringFind(body, pat);
   if(k < 0) return "";
   int colon = StringFind(body, ":", k);
   if(colon < 0) return "";
   int i = colon + 1;
   while(i < StringLen(body) && StringGetCharacter(body, i) == ' ') i++;
   if(i >= StringLen(body)) return "";
   if(StringGetCharacter(body, i) == '"')
     {
      int start = i + 1;
      int end = StringFind(body, "\"", start);
      if(end < 0) return "";
      return StringSubstr(body, start, end - start);
     }
   int end2 = i;
   while(end2 < StringLen(body))
     {
      ushort ch = StringGetCharacter(body, end2);
      if(ch == ',' || ch == '}') break;
      end2++;
     }
   string raw = StringSubstr(body, i, end2 - i);
   StringTrimLeft(raw);
   StringTrimRight(raw);
   return raw;
  }

double JsonNum(string body, string key)
  {
   string s = JsonStr(body, key);
   if(s == "") return 0;
   return StringToDouble(s);
  }

string Escape(string s)
  {
   StringReplace(s, "\\", "\\\\");
   StringReplace(s, "\"", "'");
   return s;
  }
//+------------------------------------------------------------------+
