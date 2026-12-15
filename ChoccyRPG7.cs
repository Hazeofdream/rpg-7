using System.Reflection;
using SPTarkov.Common.Models.Logging;
using SPTarkov.DI.Annotations;
using SPTarkov.Server.Core.DI;
using SPTarkov.Server.Core.Helpers.Server;
using SPTarkov.Server.Core.Models.Common;
using SPTarkov.Server.Core.Models.Spt.Mod;
using SPTarkov.Server.Core.Models.Spt.Tables;

namespace ChoccyRPG7;

public record ModMetadata : IModMetadata
{
    public string ModGuid { get; init; } = "com.choccy.rpg7";
    public string Name { get; init; } = "RPG7";
    public string Author { get; init; } = "Choccy";
    public List<string>? Contributors { get; init; }
    public SemanticVersioning.Version Version { get; init; } = new("2.0.0");
    public SemanticVersioning.Range SptVersion { get; init; } = new("~4.1.6");
    public List<string>? Incompatibilities { get; init; }
    public Dictionary<string, SemanticVersioning.Range>? ModDependencies { get; init; } = new()
    {
        { "com.wtt.commonlib", new SemanticVersioning.Range(">=3.0.6 <4.0.0") }
    };
    public string? Url { get; init; }
    public bool HasPrepatcher { get; init; } = false;
    public string License { get; init; } = "CC-BY-3.0";
}

public record Rpg7Config
{
    public double ExplosionMin { get; init; } = 30;
    public double ExplosionMax { get; init; } = 45;
}

// Everything the old TS postDBLoad did by hand now lives in db/ as WTT-ServerCommonLib JSON:
//   db/CustomItems                 launcher, both iron sights, PG-7VL round, preset, inventory slots
//   db/CustomAssortSchemes         Prapor assort (was Item_Preset.json)
//   db/CustomLootspawns            Reserve loose loot (was Spawns.json)
[Injectable(TypePriority = OnLoadOrder.Preload + 10)]
public class ChoccyRpg7(
    WTTServerCommonLib.WTTServerCommonLib wttCommon,
    TemplateTable templateTable,
    ModHelper modHelper,
    ISptLogger<ChoccyRpg7> logger) : IOnLoad
{
    private static readonly MongoId Pg7vlTpl = new("65f484909638b1821d56149e");

    public async Task OnLoadAsync(CancellationToken cancellationToken)
    {
        var assembly = Assembly.GetExecutingAssembly();

        await wttCommon.CustomItemServiceExtended.CreateCustomItems(assembly);
        await wttCommon.CustomAssortSchemeService.CreateCustomAssortSchemes(assembly);
        await wttCommon.CustomLootspawnService.CreateCustomLootSpawns(assembly);

        ApplyConfig(assembly);
    }

    private void ApplyConfig(Assembly assembly)
    {
        var modPath = modHelper.GetAbsolutePathToModFolder(assembly);
        Rpg7Config config;
        try
        {
            config = modHelper.GetJsonDataFromFile<Rpg7Config>(modPath, "config.json") ?? new Rpg7Config();
        }
        catch (Exception ex)
        {
            logger.Warning($"[RPG7] Could not read config.json, using defaults: {ex.Message}");
            config = new Rpg7Config();
        }

        if (!templateTable.Items.TryGetValue(Pg7vlTpl, out var round) || round.Properties is null)
        {
            logger.Error("[RPG7] PG-7VL template missing after item creation; explosion config not applied");
            return;
        }

        round.Properties.MinExplosionDistance = config.ExplosionMin;
        round.Properties.MaxExplosionDistance = config.ExplosionMax;
    }
}
