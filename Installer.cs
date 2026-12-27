using System;
using System.IO;
using System.Text;
using System.Drawing;
using System.Linq;
using System.Reflection;
using System.Diagnostics;
using System.Text.RegularExpressions;
using System.Collections.Generic;
using System.Security.Cryptography;
using System.Windows.Forms;
using Microsoft.Win32;
[assembly:AssemblyTitle("Pathologic 3 简体中文 • GPT-6.3 Astra")]
[assembly:AssemblyVersion("0.70.1.0")]
class Patch {
    const string title = "Pathologic 3 · 简体中文  v0.70.1  预览版";
    static string[] tables={"English","English_Dialogs","English_Subtitles"};
    static string Hash(byte[] b) {
        using(var h=SHA256.Create()) return BitConverter.ToString(h.ComputeHash(b)).Replace("-","").ToLowerInvariant();
    }
    static void Require(bool ok,string msg) { if(!ok) throw new InvalidDataException(msg); }
    static string Folder(string root) {return Path.Combine(root,"Pathologic3_Data","StreamingAssets","Localizations");}
    static string Guess() {
        var roots = new List<string>{AppDomain.CurrentDomain.BaseDirectory};
        string steam=Registry.GetValue(@"HKEY_CURRENT_USER\Software\Valve\Steam","SteamPath",null) as string;
        if(steam!=null){
            roots.Add(Path.Combine(steam,"steamapps","common","Pathologic 3"));
            try {
                foreach(string line in File.ReadLines(Path.Combine(steam,"steamapps","libraryfolders.vdf"))){
                    var fields=line.Split('"');
                    if(fields.Length>=5 && fields[1]=="path") roots.Add(Path.Combine(fields[3].Replace(@"\\",@"\"),"steamapps","common","Pathologic 3"));
                }
            }catch(IOException){}catch(UnauthorizedAccessException){}
        }
        return roots.FirstOrDefault(r=>File.Exists(Path.Combine(r,"Pathologic3.exe")))??"";
    }
    static byte[] Merge(byte[] input,StreamReader patch) {
        var map=new Dictionary<string,string>(StringComparer.Ordinal);
        string line;
        while((line=patch.ReadLine())!=null){
            var pair=line.Split('\t');Require(pair.Length==2 && pair[1].Length>0,"译文格式错误");map.Add(pair[0],pair[1]);
        }
        var utf=new UTF8Encoding(false,true);
        var lines=utf.GetString(input).Split(new[]{"\r\n"},StringSplitOptions.None);
        var controls=new Regex(@"<[^<>\r\n]+>|\{[^{}\r\n]+\}|\\[nrt]|\d\d:\d\d:\d\d,\d{3} --> \d\d:\d\d:\d\d,\d{3}");
        for(int i=0;i<lines.Length;i++){
            string s=lines[i];int a=s.IndexOf('{'),b=s.IndexOf("} ",StringComparison.Ordinal);if(a<0||b<a) continue;
            string k=s.Substring(a+1,b-a-1),zh;
            if(!map.TryGetValue(k,out zh)) continue;
            string source=s.Substring(b+2);
            // This diary uses angle brackets for literal editorial notes in each language.
            if(k=="Note.Day10_Q15_BullFellIntoTheStillwater.Day10_Q15_EngineerDiary.Description")
                source=source.Replace("<crossed out>","<已划去>").Replace("<the diary entries cut off here>","<日记到此中断>");
            // The English balance tutorial is blank. Its Russian counterpart uses this binding.
            if(k=="Prologue.Notifications.Tutorial.Notification_HUDBalanceTutorial_Prologue.Description" && source=="")
                source="<InputActions/Weapon/Tags>";
            // Build 26404273: two absent input actions and one mouse-only action
            // in the gamepad tutorial. Only the exact key/token pairs may change.
            if(k=="Notifications.HintOpenMM.Description")
                source=source.Replace("<InputActions/UI/Tags>","<InputActions/UI/Mind>");
            if(k=="Prologue.Notifications.Hints.Notification_Hint_Matches.Description")
                source=source.Replace("<InputActions/Weapon/Match>","<InputActions/Inventory/UseSelectedSlot>");
            if(k=="Prologue.Notifications.Tutorial.Notification_PrototypeFogTutorial_Gamepad_Prologue.Description")
                source=source.Replace("<InputActions/Movement/Look>","<InputActions/UI/WeaponSelectorNavigation>");
            Require(controls.Matches(source).Cast<Match>().Select(m=>m.Value).SequenceEqual(controls.Matches(zh).Cast<Match>().Select(m=>m.Value)),"控制符不匹配："+k);
            lines[i]=s.Substring(0,b+2)+zh;map.Remove(k);
        }
        Require(map.Count==0,"译文键缺失"); return utf.GetBytes(string.Join("\r\n",lines));
    }
    // Some build 26404273 definitions still request a key from a different
    // export group. Copy only the listed, already-validated Chinese values.
    static byte[] AddLookups(byte[] merged) {
        var utf=new UTF8Encoding(false,true);
        string text=utf.GetString(merged);
        Require(text.StartsWith("\uFEFF",StringComparison.Ordinal) && text.EndsWith("\r\n",StringComparison.Ordinal),"基础文本编码或行尾不符");
        var values=new Dictionary<string,string>(StringComparer.Ordinal);
        foreach(string line in text.Substring(1).Split(new[]{"\r\n"},StringSplitOptions.RemoveEmptyEntries)){
            int end=line.IndexOf("} ",StringComparison.Ordinal);
            Require(end>1 && line[0]=='{',"基础文本格式错误");
            values.Add(line.Substring(1,end-1),line.Substring(end+2));
        }
        var extra=new StringBuilder();
        var added=new HashSet<string>(StringComparer.Ordinal);
        using(var reader=new StreamReader(Assembly.GetExecutingAssembly().GetManifestResourceStream("Lookups"),utf)){
            string line;
            while((line=reader.ReadLine())!=null){
                var pair=line.Split('\t');
                Require(pair.Length==2 && !values.ContainsKey(pair[0]) && added.Add(pair[0]),"补充键重复或格式有误");
                string value;
                Require(values.TryGetValue(pair[1],out value) && Regex.IsMatch(value,"[一-龥]"),"补充键缺少中文来源："+pair[1]);
                extra.Append("{").Append(pair[0]).Append("} ").Append(value).Append("\r\n");
            }
        }
        Require(added.Count==66,"补充键数量不符");
        return utf.GetBytes(text+extra.ToString());
    }
    // VideoWindow selects text by UI language, not by voice language. Only
    // these two clips have parallel timelines in this build's English slot.
    static string VideoRuHash() {
        using(var r=new StreamReader(Assembly.GetExecutingAssembly().GetManifestResourceStream("VideoRuHash"))){
            string hash=r.ReadToEnd().Trim();
            Require(Regex.IsMatch(hash,"^[a-f0-9]{64}$"),"俄配字幕校验值无效");
            return hash;
        }
    }
    static byte[] RussianVideoTiming(byte[] merged) {
        var utf=new UTF8Encoding(false,true);
        string text=utf.GetString(merged);
        Require(text.StartsWith("\uFEFF",StringComparison.Ordinal),"字幕编码不符");
        var lines=text.Substring(1).Split(new[]{"\r\n"},StringSplitOptions.None);
        foreach(string clip in new[]{"cutscene_intro_station","cutscene_simon2"}){
            string en="{Videos.English."+clip+".Name} ",ru="{Videos.Russian."+clip+".Name} ";
            int dst=Array.FindIndex(lines,l=>l.StartsWith(en,StringComparison.Ordinal));
            int src=Array.FindIndex(lines,l=>l.StartsWith(ru,StringComparison.Ordinal));
            Require(dst>=0 && src>=0 && dst==Array.FindLastIndex(lines,l=>l.StartsWith(en,StringComparison.Ordinal))
                && src==Array.FindLastIndex(lines,l=>l.StartsWith(ru,StringComparison.Ordinal)),"过场字幕键异常："+clip);
            string value=lines[src].Substring(ru.Length);
            Require(value.Length>0 && value!=lines[dst].Substring(en.Length),"过场字幕分支异常："+clip);
            lines[dst]=en+value;
        }
        return utf.GetBytes("\uFEFF"+string.Join("\r\n",lines));
    }
    static string VideoStatus(bool ru) {return "过场时码："+(ru?"俄配":"英配")+"（车站开场、西蒙的信）。";}
    static void WriteNew(string path,byte[] content){
        using(var fs=new FileStream(path,FileMode.CreateNew,FileAccess.Write,FileShare.None)){fs.Write(content,0,content.Length);fs.Flush(true);}
    }
    static void Replace(string path,byte[] content,string oldHash){
        string tmp=path+"."+Guid.NewGuid().ToString("N")+".tmp";
        try {
            WriteNew(tmp,content);
            Require(Hash(File.ReadAllBytes(tmp))==Hash(content),"临时文件校验失败");
            Require(Hash(File.ReadAllBytes(path))==oldHash,"文件已被其他程序修改："+path);
            File.Replace(tmp,path,null);
        }finally{if(File.Exists(tmp))File.Delete(tmp);}
    }
    // Build 26404273: Chianti regular & outline point to Noto Sans Light (933).
    // Use the same bundled SC fallback (934) as the other in-game typefaces.
    static byte[] FontFallback(byte[] source){
        var copy=(byte[])source.Clone();
        foreach(int offset in new[]{26481896,26482752}){
            Require(BitConverter.ToInt64(source,offset)==933,"字体引用不匹配");
            Buffer.BlockCopy(BitConverter.GetBytes(934L),0,copy,offset,8);
        }
        // ThoughtTextControl and projected tags use custom materials bound to
        // Vollkorn's dynamic atlas (38). Populate it directly from bundled SC
        // instead of sending CJK glyphs to a separate fallback submesh.
        const int sourceFace = 26488648;
        Require(BitConverter.ToInt64(source,sourceFace)==314 &&
                BitConverter.ToInt64(source,26486024)==311,"思绪字体引用不匹配");
        Buffer.BlockCopy(BitConverter.GetBytes(311L),0,copy,sourceFace,8);
        return copy;
    }
    // Known older outputs only. Never treat a third-party modification as ours.
    static readonly Dictionary<string,string[]> older=new Dictionary<string,string[]>{
        {"sharedassets0.assets",new[]{"048725f1af655f1c6f952272174f40bbbc81ba5caee7d56273fb6a9ad0dba6c0"}},
        {"English",new[]{"8a8926ea9aa00cce0fa6d775d640386c6017915ebde6ee9ce965373ff2cfc972",
            "bcf776c8ebce1247137539d12177a17f13e439730b2a43a896a8cd6e42f228e8",
            "080859a0652978d9cb72765b893cebdc7bfc0684e1757ce6a08a9bd429290b73",
            "728f89a3c66e636c6d85530f2469cc1217fc033d21ea7cabf5deff78429f4386",
            "09818b7479374247f6b17c9f1e331a70d628c33615cbc065c555c681bf86ee87",
            "c2a433abf54877dde3257eb02a6bf7109f6baf07d750304f4f3b555149550d1e",
            "bc60f750e827346392b0b48acbc36c933da6a16802ff09fac5f344f8d518a79e",
            "e820be093efe8869f83eed88e93d694eaa590e114a704df5dd85980b3cc88b4b",
            "da38a0c1fd6e212f427b55f0148e042649fe87c5a611fd2a8e2aaad5cfaf4930",
            "c6f3117afc89ee65dd1596ba25536051368afb5232a24dbdb6fd4a55d8cd0027",
            "631c23d596f7ec86a371a5ddd25171cf0c50593c45a42ee5ae1ecafd08e011ae",
            "6f9f5c55997a7d39494891627877210b10a577c4cbb2e8325716aac891688039",
            "101439faf0cc778d30e8a06cba3c0d81e49f01fbe6175452999e7de3f4c6e3b5",
            "00e8c1bee3907c1e4e6c16ba770d2264ee82bbcd501d704314af42bbd335f210",
            "1b1a31850e6be6ba7894704bdebe16b0b22d6d95ac704acd388acb8ed29433ec",
            "e9bb29cb15bf0b9b23b131128e0cce7ed04eccd04136d8adfb9624ebed87c00e",
            "f188af596df4e19936d980b154c7715a1588ab1a750c09eaceaf428ba8376392",
            "240d61151509744309b6fd76796211ef07514761a0d0a7acd8069cca74bedee7",
            "ce534de4f6610ddaac7c36aa9d90ed0790be7e51353dd94ca28d9398b123b73d",
            "3c18e5b2c06dbd7e0db5cc4422a3edca5846bc3bca3c9afbb899af946c332f7e",
            "68c4a93c2f18db6c418bb1b7c343047ceed104518b97ecac67c7223ee9595895",
            "3033da13e1e0d69a3d713f5a1a8c2cc9c6c552dde8207002e3b824cd32f86271",
            "084c0ab78a481632125af1cf23bbe28704062427ab6c7c2e546589468d17eab9",
            "aec5e4952a304ccfef069b2b4b0e91795223819f16251f957dc8a35a2a636169",
            "36f6c6deae2309f82100582ad045bef6bd2d6f6848148a6f11a399b10651b249",
            "6c8941861028a369d30064c07b05445c079b9479912e62be8bc7ac88f453c6d9",
            "b6f1856b58501746abacb97a456f1d6795850e6c867bcf30d0584761c7e64b06",
            "9725e3f9ddab071b3ccc871d214727c8d438063ca577a518d3e33fa00ba0961d",
            "26ffa055ccf653252cebdd420724e818c17594c4ed8091063968adefa348b3b0",
            "47133fa202794be0550117bf49b1cb6d1ad8f3ae59b314edefe71f637025302e",
            "77840f46c5322959122b42387a1ff7fde286a8578d126910e4d0382cbbf5c64c",
            "cb3eb7370dab4d407f232a31896d915e6e2f2026581501febe785bbef4ba71d6",
            "a0b646136cd62a18896cbea0cd958edca7efa7f92372a3529daa49e84bc70e18",
            "ecc097a606a0db40771c126a20ca59591060f39415931c087e902fa274627457",
            "06e53d498f45a4e4197727749e5b8d5dc6a1502ce54f23edce611a8d9e7b3fd3",
            "e747efca8569e8121cdb91c04504258ebeea2ee0c5c9d1b41ef8d0831468ab7e",
            "db791847f1c990dfbd22d92be471363a62a3ec1ca4459d28cb76ee2d06d0d9cf",
            "ca7cea0094922595dd6ca9f6f701c6f8bf9a9268fa331d90363246d171a943f3"}},
        {"English_Dialogs",new[]{"c5d88d9326c7e8b90b351441a7029fd144dbc31183cc27fe01654d8edf58e980",
            "2d91aa9d385c5e75084eb0fa98a46c5e818b3fd4ee9c88f510ace702b7f02bda",
            "71a28925c891d44a8f6ffecb68821319646b7b007e6e4ac9ec0a9dc8ab90ae26",
            "5577c1ed06c7f4a5f4bf457ec8cd2e63ad31bd8e96d60af6fa099b3659fbbd28",
            "fc62e74f512e777bebfcb15bb9a508e1b9e6a42cdb8c7199435d729a186b4250",
            "0605023ff0afc2244f981b98d66fb93148b8b4de85732486f8c9141a7769218c",
            "1c053c97daa6dd2d9f64706fa9827f5195a2c2742a407dd3224c0c1ad64076cc",
            "8bfbada40d35268253a00feae35da8553359d13f7deac8c50ce3b64628906aef",
            "89b4bad2443529ec08ef93bc34f265d46f88bb0ca1f51e61bbc48b885391f06a",
            "aebcf2e0111e1b459584b90e5e95b71c511f2dcae436b486784474b693f08427",
            "89d54874be28841fab4a66491364f98a5b0370090fdf383cd0b5ec6b9486ab2e",
            "9f25ecb6143a834903d11a1429e8aa1421597dbd0ccabf00b73075dee67b21fa",
            "a143abba0b2c3a5e54464e86f1347cb6f9b004a2cdcb5f9521f2a6a28b19ca44",
            "aa386d2bdc3aac7e9afb1233cbab9521196c4004bc44fc8bfe25ddcf23b07f6f",
            "48fb3554777dd913a08527261d292d4ceb64ad8714baef3fbbe4425003bf617e",
            "32c625d855745eaafb5f773b7a4d9bf4febb4eec05f1ca09735cb1deb2487fbb",
            "fd4e1dad1306055bb1a78b731dbb188893001c7849c877834dc7983713a2a6e1",
            "7892c72d7aa6d5a11b5786ebca26a3badb22e348b8c78e04de14daecb4355338",
            "6c0cd40e10ac33b74e84676982076789dda250c747c256804e1695ef26b07f36",
            "c4b3e3cc9d2158ba0fe48b3912ef45811325c2c7073b35d5456e9492a0ae57bc",
            "332b60bea9eaf1a6a4ead9fd8691467fcc3ebc08062c6100ac28df0d3fd2aed9",
            "7bff12eae84437879ef7e499550cbe68fcaec40fea3a0a5bdd67c6eb4ff9c13c",
            "e082e9874abd9308aca9fbca15c0ac4d0f9702a756cedb5c875e9c28df89d8ec",
            "4f952a7f93c75e9c7d8d7d81fe15b1d1322cd697259055d0599e90fc364d03c4",
            "657221ff1c0ea5e574a1be749f9059052fe77b0cf1b7b608552a756ce8bac973",
            "726ae526eec5ddf433068d8d9b65c2b58ac93eca4953af435c934aabcd832601",
            "21cc69da70e883bce702e93a86d979f3e565978983e769840618d66c6207f372",
            "9cca3aad6311aaff69e41afd55a704906ce467d6938f711f0d8858f95022b3d4",
            "f9d7d5e8c744c9209c84bec7c8e4bc6b5826f2879731c5b204e81946e4412ff7",
            "801f01c6803d342d6a24d83473ea38e145ddfe87ee9f33a40abf23c7ab5a7bff",
            "a86313147b9bc35104c02307faf885339bb6bde8d2e59fc9f79ba939c54ce9c0",
            "459c36441fd4788240efe482561bd293cfe9cdbdbeaad0ea8887867444183241",
            "14f8b0fbc407c0bda0fd1fc760437e5eb06364ff894cd1f3bb5074c2cf97bb32",
            "d858746d6329406ee47871c07beb757e8423484e24a7ca369df761a501f517a7",
            "bb1d085fbbed122f56ec6d42125c2a9d203431bb7479fbc327b2d75f585d8e29",
            "5f3618b75901d1c497ecc57d3ea6c115cb4a5453a593007a4734386542993305",
            "73e93d66da7236f7a98f4702731907ef4e508bcaff58445a946dfa5207dde9b4",
            "2b6515c207f727c0bd36f8eb03c73ad72c570d77c4fe28f69c10e03fda780b4a",
            "4ba2a8fed3c24f5c13b78445f1cf553db2794caae3c5df55c025698231580213",
            "bc78140400d8b90e59739368012db923519e0e94b755da7fd93999e56ba57743",
            "40f2cbcba6e1daecc7c87d038ba85e3c7863d6a938729fc3bf6879cf5f45821a",
            "c5a0c9f3df1dff9e08d50615c3693c9535d46e96e0f58176700c440e6adc50bb",
            "f9788463b2c6566afab3aa97313d2114adbcfd070d71e219f7d89e710a363d8f",
            "6911f66763fec5b6e809964650cb2d57cea375cb4ef82a4122e3c2626849d49e",
            "e6d28ed5d1eaf7e5c02f4a328579b990df9f45341f8ae3deaffc50620684b1b4",
            "684e546a38c401297c2c5aec4e690bdc10545d26b2e7dfca4806eda4204d26cf",
            "51784849135d303600763dc135d77786b49f7f8d06025f38c834b01552e45af9",
            "789474f0f5aef2bd7c17a2f0b9a05d8571149a14cdb8764211f4a0bddedfde59",
            "a5cc53d3ff842cb095687fe09341a7d54ed27cdac31c4091a02dcf3ba072ef23",
            "85efd944fdca64c4f70aff3d5bdb717149651de185e29e723e2a03912de89324",
            "8999767279898c6650b2ce18b74f565bb540ec057a685f16fa007aa12a3808ad",
            "b0aab38361879adebae57d263b60501b197dd88074a66bbdd32094b14f7a332f",
            "7eb4e23cff4973a705050494bcccf2197b586c7fd6214797cfc500ccdef229be",
            "cb53550ef722d9570e9cb74685c83535e864835949aaa6329837ade894f0a310",
            "f138ef72b568d9a28f3a9e5ab941f7f437de5d2ace61155c02f0f4672ae2306a",
            "92e4672080a273064d89edaef70bdae23edb11dccd0378ead75771fa71ac3f72",
            "ccccf83ec30b8b584c4b929c730981422c4f922774c0ebc11a20b1f71568a493",
            "9341b3177fd2a1a47771524612d49e82d80b4d6ccfc77bcd59d9a075b7d6681b",
            "c529ae2f7bca7c241a98520fc319000c978cfececa32cf6346fcd3d8aabe4f71",
            "8aaf5f8d42dba1cf4a5afa6dc34753cf6b5d5e221f0dc3c5c2638d8ea92dac8d"}},
        {"English_Subtitles",new[]{"9ccf47d84ea7c95258618bbfcf531d69c23e7b914f9276ae824cf560aa7d93f4",
            "18eb40dd2e8b2d17525cbec2ee0d2c9204d41e6661eeb3f9307a152564fe31d6",
            "d29e526140f8c0adb6b75bdc9b331856d00aee660efd9db14ba4e45db2171f86",
            "8d9fa7b20475c98ce2758598962e7fe7589e4ad0c0f7b85881935004a4b818d4",
            "4be3544cc78d599576466b1c98662b2583584a756f26455cd68b36f599de3ef6",
            "fdc5f078e2f20592cb0a398622e0e7a76b5fcc42a8f9efc914bc4765254893c2",
            "b573be840e66a05e3d8c2a5029e045a2c933badc16b99edb5b836ab6f59d8c30",
            "95e1ff9dce77b1f43548f3a5658b4b9ea5ccb64802fe454c8179fb6b3de5f0a6",
            "bd2ba249a09e75469561ce380a2c4b7afd7d6dfd1724270d329aa51dc90f679f",
            "df203a69fbb9c9b31f6a0d10c6dc231834e81057dc0a1083eafe705c8e181f11",
            "3551e13d6c791d59505cb4e5151d1469f083eca9c643edfde1f30c48e281a29c",
            "74e7635dabaff0124cf3fd35725359bee53e4b89781c60f9c86b00bc2fd05f17",
            "be88145d6d7e9f0f672556b29be5a35df1980fba4a0dbdb17dc4d05eb01c48b7",
            "5b9e9e756bf0f0f4745ece42971fa55bae3af628be6002b7e71750949a841132",
            "282e13dd9f5e1880dce5362e43d769011fdac7f9a468e976c4201a9b26b96376",
            "78d58df4f28b3ab18f3c7368d34fa2be5ac1bae9fa1579ef47a4d4cfcad5c499",
            "4ac9686a0f5789ac60b1a99f7d4394e38012cfca7c759e737ebdace5169f2c02",
            "d06becdf879ff3fe16633721ef7a8585d4b675ea7ccfb0d27a86e2222740d01f",
            "4c83ca1ba333c272bbb96cc80ccb62b627e53ea3da1199926d16fe77bdaabc8b",
            "417a60b85011e9f715cf8c72a36c216c5e8fab154ab803a3696dd8cdec72a999",
            "bad0c4cab9df4a543f7709c914658f0e0e3b84b62cf6536d72fedf6173cd3006"}}
    };
    class Change {public string Path,Backup;public byte[] Before,After,Original;}

    static string[] ExpectedHashes(StreamReader reader){
        return reader==null?new[]{"11228b43404d583b20830f81beb0f43e9c5ad40b4803038a9c4e939ca4f55d40","167cf6b8b5705c1ff22f7a2e1a1e4e4677ee6575dcd82c2ffb137c2dfe4fe719"}:reader.ReadLine().Split('\t');
    }
    // Optional, read-only report. Never include raw log lines, file paths or user text.
    static string LogSummary(string path,DateTime newestFile) {
        if(!File.Exists(path))return "未找到游戏日志。";
        try {
            var stamp=File.GetLastWriteTimeUtc(path);
            if(stamp<newestFile)return "日志早于游戏文件更新。请重启游戏，打开操作页后退出，再排查。";
            const int limit=16*1024*1024;
            var missing=new Regex(@"^The character with Unicode value \\u([0-9a-fA-F]{4,8}) was not found in the \[([^\]]{1,120})\] font asset");
            var language=new Regex(@"^LocalizationService : Load language : (\w+)\s*,");
            var codes=new List<string>();
            int count=0,chianti=0,opened=0;string slot="未记录";
            using(var stream=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete)){
                if(stream.Length>limit)return "日志超过 16 MiB，已跳过。";
                using(var reader=new StreamReader(stream,Encoding.UTF8,true)){
                    string line;
                    while((line=reader.ReadLine())!=null){
                        if(stream.Position>limit)return "日志过大，已停止读取。";
                        if(line=="ComputeEnable : InputActionRebindingsWindow")opened++;
                        var lang=language.Match(line);
                        if(lang.Success){
                            string id=lang.Groups[1].Value;
                            slot=id=="English"?"English（补丁槽）":id=="Russian"?"Russian（请切到 English）":"其他（请切到 English）";
                        }
                        var match=missing.Match(line);
                        if(!match.Success)continue;
                        count++;if(match.Groups[2].Value.StartsWith("Chianti",StringComparison.Ordinal))chianti++;
                        string code="U+"+match.Groups[1].Value.ToUpperInvariant();
                        if(codes.Count<8&&!codes.Contains(code))codes.Add(code);
                    }
                }
            }
            return "最近日志 "+stamp.ToLocalTime().ToString("yyyy-MM-dd HH:mm")+"，最后加载的文本："+slot+
                "\n改键页打开记录："+opened+" 次；缺字警告："+count+" 次（Chianti："+chianti+" 次）。"+
                (codes.Count==0?"":"\n示例："+string.Join(" ",codes));
        }catch(IOException){return "无法读取日志。";}catch(UnauthorizedAccessException){return "无权读取日志。";}
    }
    static string Diagnose(string root){
        Require(!String.IsNullOrWhiteSpace(root)&&File.Exists(Path.Combine(root,"Pathologic3.exe")),"请选中含 Pathologic3.exe 的游戏根目录。");
        var report=new StringBuilder();int installed=0,backups=0;
        DateTime newest=DateTime.MinValue;
        foreach(string name in tables.Concat(new[]{"sharedassets0.assets"})){
            bool font=name=="sharedassets0.assets";
            string path=font?Path.Combine(root,"Pathologic3_Data",name):Path.Combine(Folder(root),name+".txt");
            string[] hashes;
            using(var reader=font?null:new StreamReader(Assembly.GetExecutingAssembly().GetManifestResourceStream(name),new UTF8Encoding(false,true))){hashes=ExpectedHashes(reader);}
            string backup=path+".astra-"+hashes[0].Substring(0,12)+".bak";
            string state="缺失",bak="缺失";
            try {
                if(File.Exists(path)){
                    DateTime modified=File.GetLastWriteTimeUtc(path);if(modified>newest)newest=modified;
                    byte[] bytes=File.ReadAllBytes(path);string hash=Hash(bytes);
                    bool russian=name=="English_Subtitles" && hash==VideoRuHash();
                    if(hash==hashes[1] || russian){
                        if(name=="English_Subtitles")report.AppendLine(VideoStatus(russian));
                        state="当前补丁";installed++;
                        if(font)report.AppendLine("思绪与浮字主字库：Noto Sans SC（游戏内置）。");
                        if(name=="English"){
                            string text=Encoding.UTF8.GetString(bytes);
                            int actions=Regex.Matches(text,@"(?m)^\{UI\.ControlsInfo\.[^}\r\n]+\} [^\r\n]*[一-龥]").Count;
                            int hints=Regex.Matches(text,@"(?m)^[^\r\n]*<InputActions/[^>\r\n]+>").Count;
                            int keys=Regex.Matches(text,@"(?m)^[^\r\n]*<Key>").Count;
                            using(var map=new StreamReader(Assembly.GetExecutingAssembly().GetManifestResourceStream("Lookups"))){
                                string[] rows=map.ReadToEnd().Split(new[]{'\r','\n'},StringSplitOptions.RemoveEmptyEntries);
                                int found=rows.Count(row=>text.Contains("\r\n{"+row.Split('\t')[0]+"} "));
                                report.AppendLine("补充文本引用："+found+"/"+rows.Length+"（开场、信件、思维导图、地图和人物）。");
                            }
                            report.AppendLine("操作说明："+actions+"/63；动态提示："+hints+"/102；通用键位提示："+keys+"/7");
                        }
                    }else if(hash==hashes[0])state="原版";
                    else state=older.ContainsKey(name)&&older[name].Contains(hash)?"旧版":"不匹配";
                }
            }catch(IOException){state="读取失败";}catch(UnauthorizedAccessException){state="无权读取";}
            try {
                if(File.Exists(backup)){
                    if(Hash(File.ReadAllBytes(backup))==hashes[0]){bak="原版";backups++;}else bak="不匹配";
                }else if(state=="原版")bak="尚无需备份";
            }catch(IOException){bak="读取失败";}catch(UnauthorizedAccessException){bak="无权读取";}
            report.AppendLine(Path.GetFileName(path)+"："+state+"；备份："+bak);
        }
        report.AppendLine("当前补丁："+installed+"/4；原版备份："+backups+"/4。");
        if(installed==4 && backups==4)report.AppendLine("请选 English / 中文。动作名应显示“使用快捷栏物品”，键帽可能仍是英文。");
        else report.AppendLine("请退出游戏后点“检查文件”。如文件或备份异常，请勿强制覆盖。");
        string local=Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        if(local.Length!=0)report.AppendLine(LogSummary(Path.Combine(local,@"..\LocalLow\Ice-Pick Lodge\Pathologic 3\Player.log"),newest));
        report.Append("只读排查，未联网。日志不能证明画面正常。反馈时请附局部截图，勿发完整日志。");
        return report.ToString();
    }

    static string Run(string root,string action) {
        if(action=="diagnose")return Diagnose(root);
        bool useRussian=action=="install-ru";
        if(useRussian)action="install";
        string timing="";
        Require(action=="install"||action=="restore"||action=="check","操作无效");
        Require(!String.IsNullOrWhiteSpace(root)&&File.Exists(Path.Combine(root,"Pathologic3.exe")),"请选中含 Pathologic3.exe 的游戏根目录。");
        Require(!Process.GetProcessesByName("Pathologic3").Any(),"请先完全退出游戏。");
        string loc=Folder(Path.GetFullPath(root));var plan=new List<Change>();int installed=0, outdated=0;
        foreach(string name in tables.Concat(new[]{"sharedassets0.assets"})){
            bool font=name=="sharedassets0.assets";
            using(var reader=font?null:new StreamReader(Assembly.GetExecutingAssembly().GetManifestResourceStream(name),new UTF8Encoding(false,true))){
            string[] hashes=ExpectedHashes(reader);
            string path=font?Path.Combine(root,"Pathologic3_Data",name):Path.Combine(loc,name+".txt");
            string backup=path+".astra-"+hashes[0].Substring(0,12)+".bak";
            byte[] old=File.ReadAllBytes(path);string current=Hash(old);
            string alternate=name=="English_Subtitles"?VideoRuHash():null;
            bool patched=current==hashes[1] || current==alternate;
            if(patched){
                installed++;
                if(alternate!=null)timing=VideoStatus(current==alternate);
            }
            bool prior=!patched && older.ContainsKey(name) && older[name].Contains(current);
            if(prior)outdated++;
            Require(patched||prior||current==hashes[0],Path.GetFileName(path)+" 与支持的版本不符。请检查游戏更新或其他补丁，未覆盖文件。旧版汉化请先用原安装器还原。");
            byte[] orig=(patched||prior)?File.ReadAllBytes(backup):old;
            Require(Hash(orig)==hashes[0]&&(!File.Exists(backup)||Hash(File.ReadAllBytes(backup))==hashes[0]),"备份损坏："+backup);
            byte[] translated=font?FontFallback(orig):Merge(orig,reader);
            if(name=="English")translated=AddLookups(translated);
            Require(Hash(translated)==hashes[1],"合并校验失败："+name);
            string desired=hashes[1];
            if(alternate!=null){
                byte[] ru=RussianVideoTiming(translated);
                Require(Hash(ru)==alternate,"俄配过场字幕校验失败");
                if(useRussian){translated=ru;desired=alternate;}
            }
            if(action=="check"||(action=="install"?current==desired:current==hashes[0]))continue;
            plan.Add(new Change{Path=path,Backup=backup,Before=old,Original=orig,After=action=="install"?translated:orig});
            }
        }
        if(action=="check")return "校验通过。已安装 "+installed+" / 4 个当前版本文件。"+timing+(outdated>0?"检测到旧版，可直接升级。":"");
        if(action=="install")foreach(var item in plan){
            if(!File.Exists(item.Backup))WriteNew(item.Backup,item.Original);
            Require(Hash(File.ReadAllBytes(item.Backup))==Hash(item.Original),"备份校验失败");
        }
        var done=new Stack<Change>();
        try {
            foreach(var item in plan){
                Replace(item.Path,item.After,Hash(item.Before));done.Push(item);
                Require(Hash(File.ReadAllBytes(item.Path))==Hash(item.After),"写入后校验失败");
            }
        }catch(Exception e){
            var failed=new List<string>();
            foreach(var item in done)try{Replace(item.Path,item.Before,Hash(item.After));}catch{failed.Add(item.Path);}
            throw new IOException(e.Message+(failed.Count==0?"\n已撤回本次更改。":"\n请检查备份并手动恢复："+string.Join(", ",failed)));
        }
        return action=="install"?"安装完成。文本语言请选择 English / 中文。\n"+VideoStatus(useRussian)+"未修改配音设置。":"已还原英文和字体引用。保留 .bak 备份。";
    }
    [STAThread] static int Main(string[] args){
        if(args.Length>0){
            // Write UTF-8 explicitly, including when called via a redirected Windows pipe.
            var stdout=new StreamWriter(Console.OpenStandardOutput(),new UTF8Encoding(false)){AutoFlush=true};
            var stderr=new StreamWriter(Console.OpenStandardError(),new UTF8Encoding(false)){AutoFlush=true};
            if(args.Length!=2)return 2;
            try{stdout.WriteLine(Run(args[1],args[0]));return 0;}catch(Exception ex){stderr.WriteLine(ex.Message);return 1;}
        }
        Application.EnableVisualStyles();
        var win=new Form{Text=title,ClientSize=new Size(560,354),Font=new Font("Microsoft YaHei UI",10),StartPosition=FormStartPosition.CenterScreen,FormBorderStyle=FormBorderStyle.FixedDialog,MaximizeBox=false,AutoScaleMode=AutoScaleMode.Dpi};
        win.Controls.Add(new Label{Text="Pathologic 3   /   简体中文预览版",Font=new Font(win.Font.FontFamily,16,FontStyle.Bold),Bounds=new Rectangle(20,16,520,36)});
        win.Controls.Add(new Label{Text="由 GPT-6.3 Astra 翻译   ·   非官方   ·   部分汉化\n请退出游戏。将备份英文文本和字体引用，不改存档与配音。",Bounds=new Rectangle(22,59,525,55)});
        var dir=new TextBox{Text=Guess(),Bounds=new Rectangle(24,121,420,32)};win.Controls.Add(dir);
        var browse=new Button{Text="浏览…",Bounds=new Rectangle(454,119,82,31)};win.Controls.Add(browse);
        browse.Click+=delegate{using(var dlg=new OpenFileDialog{Filter="游戏程序|Pathologic3.exe",Title="选择 Pathologic3.exe"})if(dlg.ShowDialog()==DialogResult.OK)dir.Text=Path.GetDirectoryName(dlg.FileName);};
        var ruTiming=new CheckBox{Text="使用俄语配音时勾选：为车站开场和西蒙的信安装俄配字幕时码",Bounds=new Rectangle(24,161,520,32)};
        win.Controls.Add(ruTiming);
        int x=24;
        foreach(string act in new[]{"install","check","restore"}){
            var btn=new Button{Text=act=="install"?"安装 / 升级":act=="restore"?"还原英文":"检查文件",Bounds=new Rectangle(x,212,160,42)};
            btn.Click+=delegate{try{win.UseWaitCursor=true;MessageBox.Show(win,Run(dir.Text.Trim().Trim('"'),act=="install" && ruTiming.Checked?"install-ru":act),title);}catch(Exception ex){MessageBox.Show(win,ex.Message,title,MessageBoxButtons.OK,MessageBoxIcon.Error);}finally{win.UseWaitCursor=false;}};
            win.Controls.Add(btn);x+=176;
        }
        var diagnose=new Button{Text="操作与缺字排查（只读文件和最近的游戏日志）",Bounds=new Rectangle(24,264,512,38)};
        diagnose.Click+=delegate{
            try{win.UseWaitCursor=true;MessageBox.Show(win,Diagnose(dir.Text.Trim().Trim('"')),title);}
            catch(Exception){MessageBox.Show(win,"无法完成只读排查，请检查游戏目录和文件读取权限。",title);}
            finally{win.UseWaitCursor=false;}
        };
        win.Controls.Add(diagnose);
        win.Controls.Add(new Label{Text="Steam Windows  ·  Build 26404273  ·  保留安装器，以便还原或升级。",Bounds=new Rectangle(22,313,530,28),ForeColor=Color.DimGray});
        Application.Run(win);return 0;
    }
}
