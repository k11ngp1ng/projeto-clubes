using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Text.Json.Serialization.Metadata;

namespace Clubes.App;

internal sealed record Club(int Id, string Name, string City)
{
    public override string ToString() => $"{Name} · {City}";
}
internal sealed record Start(string Csrf, Club[] Clubs, string[] States);
internal sealed record SessionKey(string Csrf);
internal sealed record Notice(string Message);
internal sealed record Due(string Period, int Amount, string? Paid);
internal sealed record Booking(int Id, string Purpose, DateTime Starts, DateTime Ends, string Status, int SpaceId, string? SpaceName);
internal sealed record Ticket(string Kind, string Body, string? Reply, DateOnly Created);
internal sealed record Dependent(int Id, string Name, DateOnly Birth, string Relation);
internal sealed record ClubEvent(string Name, DateTime Starts, string Audience, string Target);
internal sealed record Panel(string Name, string Club, string Category, string Status, bool Vote,
    Due[] Dues, Booking[] Bookings, Ticket[] Tickets, Dependent[] Dependents, ClubEvent[] Events);
internal sealed record Space(int Id, string Name, string Kind, int Capacity, int Fee,
    [property: JsonPropertyName("cancel_hours")] int CancelHours,
    [property: JsonPropertyName("min_hours")] int MinHours,
    [property: JsonPropertyName("max_days")] int MaxDays);
internal sealed record Card(string Name, string Relation, string Number, string Code, string Qr, int Expires);
internal sealed record MembershipContract(int Id, string Name, string Status, int Amount,
    [property: JsonPropertyName("first_due")] string FirstDue, string Terms,
    [property: JsonPropertyName("auto_renew")] int AutoRenew);
internal sealed record Charge(int Id, string Description, int Amount, string Due, string Status, string? Invoice, string? Paid,
    [property: JsonPropertyName("gateway_state")] string? GatewayState);
internal sealed record ClubNotice(int Id, string Title, string Body,
    [property: JsonPropertyName("read_at")] string? ReadAt);
internal sealed record Registration(int Id, string Name, string Status, int People, DateTime Starts,
    [property: JsonPropertyName("event")] int EventId);
internal sealed record Activity(int Id, string Name, DateTime Starts, int Capacity, int Occupied, int Fee,
    DateTime Ends, string Description, string Target,
    [property: JsonPropertyName("space_name")] string? SpaceName,
    [property: JsonPropertyName("cancel_hours")] int CancelHours);
internal sealed record NoticePreferences(int Promotions,
    [property: JsonPropertyName("email_enabled")] int EmailEnabled,
    [property: JsonPropertyName("whatsapp_enabled")] int WhatsappEnabled);
internal sealed record Resources(Space[] Spaces, Card[] Cards, MembershipContract[] Contracts,
    Charge[] Charges, ClubNotice[] Notices, Registration[] Registrations, Activity[] Events, NoticePreferences Preferences,
    [property: JsonPropertyName("gateway_enabled")] bool GatewayEnabled,
    [property: JsonPropertyName("gateway_sandbox")] bool GatewaySandbox, bool Active);
internal sealed record HomeSummary(long OpenAmount, long PaidAmount, long OverdueAmount, int UnreadNotices,
    int ActiveBookings, int ActiveDependents, int PendingContracts, bool BlockedReservations, int DueDay);
internal sealed record SelfProfile(string Name, string Email, string Cpf, string Address, string District,
    string City, string Uf, string Phone, string Sex, string Civil, string Birth, string Interests, string Category, string Status);
internal sealed record ClubContact(int Id, string Name, string Address, string District, string City, string Uf, string Phone, string Email);
internal sealed record MemberAccount(SelfProfile Profile, string MemberNumber, ClubContact Club, Dependent[] Dependents);
internal sealed record AgendaEntry(DateTime Starts, DateTime Ends, string Label);
internal sealed record AgendaDay(int SpaceId, string SpaceName, string Date, AgendaEntry[] Entries);

[JsonSourceGenerationOptions(PropertyNamingPolicy = JsonKnownNamingPolicy.CamelCase)]
[JsonSerializable(typeof(Start))]
[JsonSerializable(typeof(SessionKey))]
[JsonSerializable(typeof(Panel))]
[JsonSerializable(typeof(Notice))]
[JsonSerializable(typeof(Resources))]
[JsonSerializable(typeof(HomeSummary))]
[JsonSerializable(typeof(MemberAccount))]
[JsonSerializable(typeof(AgendaDay))]
[JsonSerializable(typeof(Dictionary<string, string>))]
internal partial class ApiJson : JsonSerializerContext { }

internal sealed class ClubeApi : IDisposable
{
    private readonly HttpClient client;
    private string csrf = "";

    public ClubeApi(string address)
    {
        if (!Uri.TryCreate(address.Trim(), UriKind.Absolute, out var uri) ||
            (uri.Scheme != "http" && uri.Scheme != "https") || uri.UserInfo.Length > 0)
            throw new InvalidOperationException("Informe o endereço do servidor com http:// ou https://.");

        client = new HttpClient(new HttpClientHandler { CookieContainer = new CookieContainer(), AllowAutoRedirect = false })
        {
            BaseAddress = new Uri(uri, "/api/"),
            Timeout = TimeSpan.FromSeconds(12)
        };
    }

    private async Task<T> Send<T>(string path, JsonTypeInfo<T> type, Dictionary<string, string>? fields = null)
    {
        using var request = new HttpRequestMessage(fields is null ? HttpMethod.Get : HttpMethod.Post, path);
        if (fields is not null)
        {
            request.Headers.Add("X-CSRF-Token", csrf);
            request.Content = JsonContent.Create(fields, ApiJson.Default.DictionaryStringString);
        }
        using var response = await client.SendAsync(request);
        if (!response.IsSuccessStatusCode)
        {
            var error = await response.Content.ReadFromJsonAsync(ApiJson.Default.Notice);
            throw new InvalidOperationException(error?.Message ?? "O servidor recusou o pedido.");
        }
        return await response.Content.ReadFromJsonAsync(type)
            ?? throw new JsonException("Resposta vazia.");
    }

    public async Task<Start> StartAsync()
    {
        var start = await Send("inicio", ApiJson.Default.Start);
        csrf = start.Csrf;
        return start;
    }

    public async Task LoginAsync(string email, string password)
    {
        var result = await Send("entrar", ApiJson.Default.SessionKey,
            new() { ["email"] = email, ["password"] = password });
        csrf = result.Csrf;
    }

    public Task<Panel> PanelAsync() => Send("painel", ApiJson.Default.Panel);
    public Task<Resources> ResourcesAsync() => Send("recursos", ApiJson.Default.Resources);
    public Task<HomeSummary> SummaryAsync() => Send("resumo", ApiJson.Default.HomeSummary);
    public Task<MemberAccount> AccountAsync() => Send("conta", ApiJson.Default.MemberAccount);
    public Task<AgendaDay> AgendaAsync(int space, DateTime date) => Send(
        $"agenda?space={space}&data={date:yyyy-MM-dd}", ApiJson.Default.AgendaDay);
    public Task<Notice> LogoutAsync() => Send("sair", ApiJson.Default.Notice, new());

    public Task<Notice> SubmitAsync(string path, Dictionary<string, string> fields) =>
        Send(path, ApiJson.Default.Notice, fields);

    public void Dispose() => client.Dispose();
}
