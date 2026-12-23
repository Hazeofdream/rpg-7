using System.Reflection;
using Path = System.IO.Path;
using System.Text.Json.Serialization;
using SPTarkov.Common.Models.Logging;
using SPTarkov.DI.Annotations;
using SPTarkov.Server.Core.DI;
using SPTarkov.Server.Core.Helpers.Server;
using SPTarkov.Server.Core.Models.Common;
using SPTarkov.Server.Core.Models.Eft.Common;
using SPTarkov.Server.Core.Models.Eft.Common.Tables;
using SPTarkov.Server.Core.Models.Spt.Mod;
using SPTarkov.Server.Core.Models.Spt.Tables;
using SPTarkov.Server.Core.Services.Modding.Custom;

namespace ChoccyRPG7;

public record ModMetadata : IModMetadata
{
    public string ModGuid { get; init; } = "com.choccy.rpg7";
    public string Name { get; init; } = "RPG7";
    public string Author { get; init; } = "Choccy";
    public List<string>? Contributors { get; init; }
    public SemanticVersioning.Version Version { get; init; } = new("3.0.0");
    public SemanticVersioning.Range SptVersion { get; init; } = new("~5.0.0");
    public List<string>? Incompatibilities { get; init; }
    public Dictionary<string, SemanticVersioning.Range>? ModDependencies { get; init; }
    public string? Url { get; init; }
    public string License { get; init; } = "CC-BY-3.0";
    public bool HasPrepatcher { get; init; } = false;
}

public record Rpg7Config
{
    public double ExplosionMin { get; init; } = 30;
    public double ExplosionMax { get; init; } = 45;
}

/// <summary>One entry of db/CustomItems/*.json, keyed by the new item's ID.</summary>
public record CustomItemEntry
{
    [JsonPropertyName("itemName")] public string? ItemName { get; init; }
    [JsonPropertyName("itemTplToClone")] public string ItemTplToClone { get; init; } = "";
    [JsonPropertyName("parentId")] public string ParentId { get; init; } = "";
    [JsonPropertyName("handbookParentId")] public string HandbookParentId { get; init; } = "";
    [JsonPropertyName("fleaPriceRoubles")] public double? FleaPriceRoubles { get; init; }
    [JsonPropertyName("handbookPriceRoubles")] public double? HandbookPriceRoubles { get; init; }
    [JsonPropertyName("addtoInventorySlots")] public List<string>? AddtoInventorySlots { get; init; }
    [JsonPropertyName("addWeaponPreset")] public bool AddWeaponPreset { get; init; }
    [JsonPropertyName("weaponPresets")] public List<Preset>? WeaponPresets { get; init; }
    [JsonPropertyName("overrideProperties")] public TemplateItemProperties? OverrideProperties { get; init; }
    [JsonPropertyName("locales")] public Dictionary<string, LocaleDetails>? Locales { get; init; }
}

// After the database is loaded, before handbook (500000), trader (700000) and preset (800000) callbacks build their caches.
[Injectable(TypePriority = OnLoadOrder.Preload + 10)]
public class ChoccyRpg7(
    CustomItemService customItemService,
    TemplateTable templateTable,
    TradersTable tradersTable,
    GlobalTable globalTable,
    LocationTable locationTable,
    ModHelper modHelper,
    ISptLogger<ChoccyRpg7> logger) : IOnLoad
{
    private static readonly MongoId Pg7vlTpl = new("65f484909638b1821d56149e");
    private static readonly MongoId DefaultInventoryTpl = new("55d7217a4bdc2d86028b456d");

    private string _modPath = "";

    public Task OnLoadAsync(CancellationToken cancellationToken)
    {
        var assembly = Assembly.GetExecutingAssembly();
        _modPath = modHelper.GetAbsolutePathToModFolder(assembly);

        foreach (var file in DbFiles("CustomItems"))
        {
            var items = modHelper.GetJsonDataFromFile<Dictionary<string, CustomItemEntry>>(_modPath, file);
            foreach (var (id, entry) in items)
            {
                CreateItem(id, entry, assembly);
            }
        }

        foreach (var file in DbFiles("CustomAssortSchemes"))
        {
            var assorts = modHelper.GetJsonDataFromFile<Dictionary<string, TraderAssort>>(_modPath, file);
            foreach (var (trader, assort) in assorts)
            {
                AddAssort(trader, assort);
            }
        }

        foreach (var file in DbFiles(Path.Combine("CustomLootspawns", "CustomSpawnpoints")))
        {
            var spawns = modHelper.GetJsonDataFromFile<Dictionary<string, List<Spawnpoint>>>(_modPath, file);
            foreach (var (map, points) in spawns)
            {
                AddLooseLoot(map, points);
            }
        }

        ApplyConfig();
        return Task.CompletedTask;
    }

    private IEnumerable<string> DbFiles(string folder)
    {
        var dir = Path.Combine(_modPath, "db", folder);
        if (!Directory.Exists(dir))
        {
            return [];
        }

        return Directory.GetFiles(dir, "*.json")
            .Order(StringComparer.OrdinalIgnoreCase)
            .Select(f => Path.GetRelativePath(_modPath, f));
    }

    private void CreateItem(string id, CustomItemEntry entry, Assembly assembly)
    {
        var cloneTpl = new MongoId(entry.ItemTplToClone);
        templateTable.Items.TryGetValue(cloneTpl, out var cloneSource);

        var details = new NewItemFromCloneDetails
        {
            NewId = new MongoId(id),
            NewItemName = entry.ItemName ?? cloneSource?.Name ?? id,
            ItemTplToClone = cloneTpl,
            ParentId = new MongoId(entry.ParentId),
            OverrideProperties = entry.OverrideProperties ?? new TemplateItemProperties(),
            HandbookParentId = entry.HandbookParentId,
            FleaPriceRoubles = entry.FleaPriceRoubles,
            HandbookPriceRoubles = entry.HandbookPriceRoubles,
            Locales = entry.Locales ?? [],
        };

        var result = customItemService.CreateItemFromClone(details, assembly);
        if (!result.Success)
        {
            logger.Error($"[RPG7] Failed to create item {id}: {string.Join("; ", result.Errors ?? [])}");
            return;
        }

        foreach (var slotName in entry.AddtoInventorySlots ?? [])
        {
            AddToInventorySlot(details.NewId, slotName);
        }

        if (entry.AddWeaponPreset)
        {
            foreach (var preset in entry.WeaponPresets ?? [])
            {
                globalTable.ItemPresets![preset.Id] = preset;
            }
        }
    }

    private void AddToInventorySlot(MongoId tpl, string slotName)
    {
        if (!templateTable.Items.TryGetValue(DefaultInventoryTpl, out var inventory))
        {
            logger.Error("[RPG7] Default Inventory template not found");
            return;
        }

        var slot = inventory.Properties?.Slots?.FirstOrDefault(s => s.Name == slotName);
        var filter = slot?.Properties?.Filters?.FirstOrDefault()?.Filter;
        if (filter is null)
        {
            logger.Error($"[RPG7] Inventory slot {slotName} not found");
            return;
        }

        filter.Add(tpl);
    }

    private void AddAssort(string traderKey, TraderAssort assort)
    {
        var trader = FindTrader(traderKey);
        if (trader?.Assort is null)
        {
            logger.Error($"[RPG7] Trader {traderKey} not found, assort skipped");
            return;
        }

        trader.Assort.Items ??= [];
        trader.Assort.BarterScheme ??= [];
        trader.Assort.LoyalLevelItems ??= [];

        trader.Assort.Items.AddRange(assort.Items ?? []);
        foreach (var (key, value) in assort.BarterScheme ?? [])
        {
            trader.Assort.BarterScheme[key] = value;
        }

        foreach (var (key, value) in assort.LoyalLevelItems ?? [])
        {
            trader.Assort.LoyalLevelItems[key] = value;
        }
    }

    private Trader? FindTrader(string key)
    {
        if (MongoId.IsValidMongoId(key) && tradersTable.TryGetValue(new MongoId(key), out var byId))
        {
            return byId;
        }

        return tradersTable.Values.FirstOrDefault(t =>
            string.Equals(t.Base?.Nickname, key, StringComparison.OrdinalIgnoreCase));
    }

    private void AddLooseLoot(string map, List<Spawnpoint> points)
    {
        var location = locationTable.GetLocation(map);
        if (location?.LooseLoot is null)
        {
            logger.Error($"[RPG7] Map {map} not found, loot spawns skipped");
            return;
        }

        // Loose loot is loaded lazily; the transformer runs when the map's loot is first read.
        location.LooseLoot.AddTransformer(loot =>
        {
            if (loot is not null)
            {
                loot.Spawnpoints = (loot.Spawnpoints ?? []).Concat(points).ToList();
            }

            return loot!;
        });
    }

    private void ApplyConfig()
    {
        var config = modHelper.GetJsonDataFromFile<Rpg7Config>(_modPath, "config.json");
        if (!templateTable.Items.TryGetValue(Pg7vlTpl, out var round) || round.Properties is null)
        {
            logger.Error("[RPG7] PG-7VL round not found, config not applied");
            return;
        }

        round.Properties.MinExplosionDistance = config.ExplosionMin;
        round.Properties.MaxExplosionDistance = config.ExplosionMax;
    }
}
