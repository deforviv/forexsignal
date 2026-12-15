//+------------------------------------------------------------------+
//| FSI_Bridge.mq5 - Forex Signal Intelligence                       |
//| Pont graphique : dessine les analyses et prend les captures MT5. |
//| N'ouvre, ne modifie et ne ferme AUCUN ordre ni position.         |
//+------------------------------------------------------------------+
#property copyright "Forex Signal Intelligence"
#property version   "1.20"
#property strict

#define FSI_VERSION "1.20"

input int    TimerMs = 300;        // frequence de lecture des commandes
input string Prefix  = "FSI_";     // prefixe de TOUS les objets crees (les objets de l'utilisateur ne sont jamais touches)

string   g_inbox    = "FSI\\cmd\\inbox.cmd";   // boite aux lettres unique ecrite par l'application
datetime g_lastBeat = 0;
int      g_seen     = 0;                        // commandes lues
string   g_last     = "aucune";                 // derniere action (diagnostic)
int      g_failOpen = 0;

// Declarations anticipees (compatibilite de toutes les versions du compilateur MQL5)
void   Heartbeat();
void   ProcessCommands();
bool   ReadAll(string path, string &content);
void   HandleCommand(string content);
string DoDraw(string id, string symbol, string tf, string shot, int w, int ht, string &objs[], int nobj);
string DoClean(string id);
void   DrawObject(long cid, string id, string line);
int    DeleteById(long cid, string id);

//+------------------------------------------------------------------+
int OnInit()
  {
   FolderCreate("FSI", FILE_COMMON);
   FolderCreate("FSI\\cmd", FILE_COMMON);
   FolderCreate("FSI\\res", FILE_COMMON);
   FolderCreate("FSI\\shots");
   EventSetMillisecondTimer(TimerMs);
   Heartbeat();
   Print("FSI_Bridge v", FSI_VERSION, " actif - boite aux lettres : Common\\Files\\", g_inbox);
   return(INIT_SUCCEEDED);
  }
//+------------------------------------------------------------------+
void OnDeinit(const int reason)
  {
   EventKillTimer();
   int h = FileOpen("FSI\\heartbeat.txt", FILE_WRITE|FILE_TXT|FILE_ANSI|FILE_COMMON);
   if(h != INVALID_HANDLE) { FileWriteString(h, "stopped"); FileClose(h); }
  }
//+------------------------------------------------------------------+
void OnTimer()
  {
   ProcessCommands();
   if(TimeLocal() != g_lastBeat) { g_lastBeat = TimeLocal(); Heartbeat(); }
  }
//+------------------------------------------------------------------+
void OnTick() { }
//+------------------------------------------------------------------+
void Heartbeat()
  {
   int h = FileOpen("FSI\\heartbeat.txt", FILE_WRITE|FILE_TXT|FILE_ANSI|FILE_COMMON|FILE_SHARE_READ|FILE_SHARE_WRITE);
   if(h == INVALID_HANDLE) return;
   FileWriteString(h, "ok|" + FSI_VERSION + "|" + (string)(long)TimeLocal() + "|seen=" + (string)g_seen + "|last=" + g_last);
   FileClose(h);
  }
//+------------------------------------------------------------------+
// Lecture binaire du fichier complet : evite toute subtilite des modes texte/ANSI.
bool ReadAll(string path, string &content)
  {
   int h = FileOpen(path, FILE_READ|FILE_BIN|FILE_COMMON|FILE_SHARE_READ|FILE_SHARE_WRITE);
   if(h == INVALID_HANDLE) return false;
   int size = (int)FileSize(h);
   uchar buf[];
   if(size > 0)
     {
      ArrayResize(buf, size);
      FileReadArray(h, buf, 0, size);
     }
   FileClose(h);
   content = (size > 0) ? CharArrayToString(buf, 0, size, CP_ACP) : "";
   return true;
  }
//+------------------------------------------------------------------+
void ProcessCommands()
  {
   if(!FileIsExist(g_inbox, FILE_COMMON)) { g_failOpen = 0; return; }
   string content;
   if(!ReadAll(g_inbox, content))
     {
      g_failOpen++;
      g_last = "lecture impossible err=" + (string)GetLastError();
      if(g_failOpen > 20) { FileDelete(g_inbox, FILE_COMMON); g_failOpen = 0; }   // fichier bloque : on le purge
      return;
     }
   g_failOpen = 0;
   FileDelete(g_inbox, FILE_COMMON);   // libere la boite aux lettres avant le traitement (peut etre long)
   g_seen++;
   HandleCommand(content);
  }
//+------------------------------------------------------------------+
void HandleCommand(string content)
  {
   string cmd = "", id = "", rid = "", symbol = "", tf = "", shot = "";
   int w = 1600, ht = 900;
   string objs[];
   int nobj = 0;
   string lines[];
   int nl = StringSplit(content, '\n', lines);
   for(int i = 0; i < nl; i++)
     {
      string line = lines[i];
      StringReplace(line, "\r", "");
      int eq = StringFind(line, "=");
      if(eq < 1) continue;
      string k = StringSubstr(line, 0, eq);
      string v = StringSubstr(line, eq + 1);
      if(k == "CMD") cmd = v;
      else if(k == "ID") id = v;
      else if(k == "RID") rid = v;
      else if(k == "SYMBOL") symbol = v;
      else if(k == "TF") tf = v;
      else if(k == "SHOT") shot = v;
      else if(k == "W") w = (int)StringToInteger(v);
      else if(k == "H") ht = (int)StringToInteger(v);
      else if(k == "OBJ") { ArrayResize(objs, nobj + 1); objs[nobj++] = v; }
     }
   if(rid == "") rid = id;
   string result = "ERR|commande inconnue";
   if(cmd == "PING")       result = "OK|pong";
   else if(cmd == "DRAW")  result = DoDraw(id, symbol, tf, shot, w, ht, objs, nobj);
   else if(cmd == "CLEAN") result = DoClean(id);
   g_last = cmd + " " + symbol + " " + tf + " -> " + StringSubstr(result, 0, 60);
   Print("FSI_Bridge: ", cmd, " id=", id, " ", symbol, " ", tf, " objets=", nobj, " -> ", result);
   int rh = FileOpen("FSI\\res\\" + rid + ".res", FILE_WRITE|FILE_TXT|FILE_ANSI|FILE_COMMON);
   if(rh != INVALID_HANDLE) { FileWriteString(rh, result); FileClose(rh); }
   else Print("FSI_Bridge: impossible d'ecrire la reponse err=", GetLastError());
   Heartbeat();
  }
//+------------------------------------------------------------------+
ENUM_TIMEFRAMES ParseTF(string tf)
  {
   if(tf == "M1")  return PERIOD_M1;
   if(tf == "M5")  return PERIOD_M5;
   if(tf == "M15") return PERIOD_M15;
   if(tf == "M30") return PERIOD_M30;
   if(tf == "H1")  return PERIOD_H1;
   if(tf == "H4")  return PERIOD_H4;
   if(tf == "D1")  return PERIOD_D1;
   return PERIOD_M15;
  }
//+------------------------------------------------------------------+
long FindOrOpenChart(string symbol, ENUM_TIMEFRAMES period)
  {
   long cid = ChartFirst();
   while(cid >= 0)
     {
      if(ChartSymbol(cid) == symbol && ChartPeriod(cid) == period) return cid;
      cid = ChartNext(cid);
     }
   return ChartOpen(symbol, period);
  }
//+------------------------------------------------------------------+
int DeleteById(long cid, string id)
  {
   string pre = Prefix + id + "_";
   int removed = 0;
   for(int i = ObjectsTotal(cid, 0, -1) - 1; i >= 0; i--)
     {
      string n = ObjectName(cid, i, 0, -1);
      if(StringFind(n, pre) == 0) { if(ObjectDelete(cid, n)) removed++; }
     }
   return removed;
  }
//+------------------------------------------------------------------+
string DoClean(string id)
  {
   int total = 0;
   long cid = ChartFirst();
   while(cid >= 0)
     {
      total += DeleteById(cid, id);
      ChartRedraw(cid);
      cid = ChartNext(cid);
     }
   return "OK|removed=" + (string)total;
  }
//+------------------------------------------------------------------+
void StyleText(long cid, string name, color clr, int size, ENUM_ANCHOR_POINT anchor)
  {
   ObjectSetInteger(cid, name, OBJPROP_COLOR, clr);
   ObjectSetInteger(cid, name, OBJPROP_FONTSIZE, size);
   ObjectSetString(cid, name, OBJPROP_FONT, "Arial");
   ObjectSetInteger(cid, name, OBJPROP_ANCHOR, anchor);
   ObjectSetInteger(cid, name, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(cid, name, OBJPROP_HIDDEN, true);
  }
//+------------------------------------------------------------------+
void DrawObject(long cid, string id, string line)
  {
   string p[];
   int n = StringSplit(line, '|', p);
   if(n < 8) return;
   string kind = p[0], key = p[1];
   datetime t1 = (datetime)StringToInteger(p[2]);
   double   p1 = StringToDouble(p[3]);
   datetime t2 = (datetime)StringToInteger(p[4]);
   double   p2 = StringToDouble(p[5]);
   color    clr = (color)StringToInteger(p[6]);
   string   label = p[7];
   string   name = Prefix + id + "_" + key;
   if(kind == "RECT")
     {
      if(!ObjectCreate(cid, name, OBJ_RECTANGLE, 0, t1, p1, t2, p2)) { Print("FSI_Bridge: ObjectCreate RECT err=", GetLastError()); return; }
      ObjectSetInteger(cid, name, OBJPROP_COLOR, clr);
      ObjectSetInteger(cid, name, OBJPROP_FILL, true);
      ObjectSetInteger(cid, name, OBJPROP_BACK, true);
      ObjectSetInteger(cid, name, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(cid, name, OBJPROP_HIDDEN, true);
      if(label != "")
        {
         string tn = name + "_t";
         if(ObjectCreate(cid, tn, OBJ_TEXT, 0, t1, MathMax(p1, p2)))
           { ObjectSetString(cid, tn, OBJPROP_TEXT, label); StyleText(cid, tn, clr, 9, ANCHOR_LEFT_LOWER); }
        }
     }
   else if(kind == "HLINE" || kind == "TREND")
     {
      if(!ObjectCreate(cid, name, OBJ_TREND, 0, t1, p1, t2, p2)) { Print("FSI_Bridge: ObjectCreate LINE err=", GetLastError()); return; }
      ObjectSetInteger(cid, name, OBJPROP_COLOR, clr);
      ObjectSetInteger(cid, name, OBJPROP_WIDTH, kind == "HLINE" ? 2 : 1);
      ObjectSetInteger(cid, name, OBJPROP_STYLE, (StringFind(key, "sr") == 0 || StringFind(key, "liq") == 0) ? STYLE_DASH : STYLE_SOLID);
      ObjectSetInteger(cid, name, OBJPROP_RAY_RIGHT, false);
      ObjectSetInteger(cid, name, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(cid, name, OBJPROP_HIDDEN, true);
      if(label != "")
        {
         string tn = name + "_t";
         if(ObjectCreate(cid, tn, OBJ_TEXT, 0, t2, p2))
           { ObjectSetString(cid, tn, OBJPROP_TEXT, label); StyleText(cid, tn, clr, 9, ANCHOR_RIGHT_LOWER); }
        }
     }
   else if(kind == "TEXT")
     {
      if(!ObjectCreate(cid, name, OBJ_TEXT, 0, t1, p1)) return;
      ObjectSetString(cid, name, OBJPROP_TEXT, label);
      StyleText(cid, name, clr, 12, ANCHOR_LEFT_UPPER);
     }
   else if(kind == "MARK")
     {
      if(!ObjectCreate(cid, name, OBJ_ARROW, 0, t1, p1)) return;
      ObjectSetInteger(cid, name, OBJPROP_ARROWCODE, (int)StringToInteger(label));
      ObjectSetInteger(cid, name, OBJPROP_COLOR, clr);
      ObjectSetInteger(cid, name, OBJPROP_WIDTH, 3);
      ObjectSetInteger(cid, name, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(cid, name, OBJPROP_HIDDEN, true);
     }
  }
//+------------------------------------------------------------------+
string DoDraw(string id, string symbol, string tf, string shot, int w, int ht, string &objs[], int nobj)
  {
   if(id == "" || symbol == "") return "ERR|id ou symbole manquant";
   if(!SymbolSelect(symbol, true)) return "ERR|symbole introuvable " + symbol;
   ENUM_TIMEFRAMES period = ParseTF(tf);
   long cid = FindOrOpenChart(symbol, period);
   if(cid <= 0) return "ERR|ouverture du graphique impossible err=" + (string)GetLastError();
   // attendre brievement que le graphique soit charge (3 s max : on dessine quand meme ensuite)
   for(int i = 0; i < 12; i++)
     {
      if(iBars(symbol, period) > 50 && ChartGetInteger(cid, CHART_VISIBLE_BARS) > 0) break;
      Sleep(250);
     }
   ChartSetInteger(cid, CHART_BRING_TO_TOP, true);
   ChartSetInteger(cid, CHART_AUTOSCROLL, true);
   ChartSetInteger(cid, CHART_SHIFT, true);
   ChartSetInteger(cid, CHART_SCALE, 2);
   ChartNavigate(cid, CHART_END, 0);
   DeleteById(cid, id);
   for(int j = 0; j < nobj; j++)
      DrawObject(cid, id, objs[j]);
   ChartRedraw(cid);
   if(shot == "") return "OK|objets=" + (string)nobj;
   Sleep(400);
   ResetLastError();
   if(!ChartScreenShot(cid, shot, w, ht, ALIGN_RIGHT))
      return "ERR|ChartScreenShot a echoue err=" + (string)GetLastError();
   return "OK|" + shot;
  }
//+------------------------------------------------------------------+
