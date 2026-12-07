using System.Globalization;

namespace Clubes.App;

internal sealed class FinancePage : FormPage
{
    private readonly ClubeApi api;
    private Panel panel;
    private Resources resources;
    private HomeSummary summary;
    private int filterIndex;
    private string search = "";
    private static readonly CultureInfo PtBr = CultureInfo.GetCultureInfo("pt-BR");
    private static readonly string[] Filters = ["Todas", "Em aberto", "Vencidas", "Pagas", "Canceladas"];

    private sealed record Item(string Reference, string Description, long Amount, DateTime Due, string Status,
        string? Paid, Charge? Charge)
    {
        internal bool Overdue => Status == "Aberta" && Due.Date < DateTime.Today;
    }

    public FinancePage(ClubeApi api, Panel panel, Resources resources, HomeSummary summary) : base("Meu financeiro")
    {
        this.api = api;
        this.panel = panel;
        this.resources = resources;
        this.summary = summary;
        Render();
    }

    private async Task Reload()
    {
        var panelTask = api.PanelAsync();
        var resourcesTask = api.ResourcesAsync();
        var summaryTask = api.SummaryAsync();
        await Task.WhenAll(panelTask, resourcesTask, summaryTask);
        panel = await panelTask;
        resources = await resourcesTask;
        summary = await summaryTask;
        Render();
    }

    private IEnumerable<Item> Items()
    {
        foreach (var due in panel.Dues)
        {
            var month = DateTime.ParseExact(due.Period, "yyyy-MM", CultureInfo.InvariantCulture);
            var deadline = new DateTime(month.Year, month.Month, Math.Min(summary.DueDay, DateTime.DaysInMonth(month.Year, month.Month)));
            yield return new("Competência " + due.Period, "Mensalidade · " + month.ToString("MM/yyyy"),
                due.Amount, deadline, due.Paid is null ? "Aberta" : "Paga", due.Paid, null);
        }
        foreach (var charge in resources.Charges)
            yield return new("Cobrança #" + charge.Id, charge.Description, charge.Amount,
                DateTime.ParseExact(charge.Due, "yyyy-MM-dd", CultureInfo.InvariantCulture), charge.Status, charge.Paid, charge);
    }

    private void Render()
    {
        Form.Clear();
        Heading("Meu financeiro");
        Line("Mensalidades, parcelas e taxas do seu clube em um só lugar.");
        InfoCard("Em aberto", Money(summary.OpenAmount), "Deste total, " + Money(summary.OverdueAmount) + " está vencido.");
        InfoCard("Pagamentos registrados", Money(summary.PaidAmount), "Valores de todas as competências cadastradas.");
        if (summary.BlockedReservations) Line("As reservas estão bloqueadas por pendência além da tolerância. Procure a tesouraria para regularizar.");
        var filter = Choices("Situação", Filters, filterIndex);
        var term = Field("Buscar descrição ou competência", new Entry { Text = search, Placeholder = "Ex.: mensalidade, reserva, 12/2026", MaxLength = 200 });
        ActionButton("Aplicar filtros", () =>
        {
            filterIndex = Math.Max(0, filter.SelectedIndex);
            search = term.Text?.Trim() ?? "";
            Render();
            return Task.CompletedTask;
        });
        ActionButton("Atualizar financeiro", Reload);
        if (resources.GatewayEnabled) Line(resources.GatewaySandbox ? "Asaas Sandbox · pagamentos de teste." : "Asaas Produção · pagamentos reais.");
        else Line("Recebimento registrado pela tesouraria. Pix e boleto dependem da configuração do clube.");
        var entries = Items().Where(i => filterIndex switch
        {
            1 => i.Status == "Aberta",
            2 => i.Overdue,
            3 => i.Status == "Paga",
            4 => i.Status == "Cancelada",
            _ => true
        }).Where(i => string.IsNullOrEmpty(search) || $"{i.Description} {i.Due:MM/yyyy} {i.Reference}".Contains(search, StringComparison.OrdinalIgnoreCase))
            .OrderBy(i => i.Status == "Aberta" ? 0 : i.Status == "Paga" ? 1 : 2).ThenBy(i => i.Due).ToArray();
        Heading($"Lançamentos · {entries.Length}");
        if (entries.Length == 0) Line("Nenhum lançamento encontrado com estes filtros.");
        foreach (var entry in entries)
        {
            Divider();
            Heading(entry.Description);
            Line(Money(entry.Amount) + " · " + (entry.Overdue ? "Vencida" : entry.Status == "Aberta" ? "Em aberto" : entry.Status));
            Line($"Vencimento: {entry.Due:dd/MM/yyyy} · {entry.Reference}");
            if (entry.Paid is not null) Line("Recebimento registrado: " + PaidDate(entry.Paid));
            if (entry.Status == "Paga")
            {
                ActionButton("Copiar comprovante do registro", async () =>
                {
                    await Clipboard.Default.SetTextAsync(Receipt(entry));
                    await DisplayAlertAsync("Financeiro", "Comprovante copiado.", "OK");
                });
                ActionButton("Compartilhar comprovante", async () =>
                    await Share.Default.RequestAsync(new ShareTextRequest { Title = "Pagamento registrado no clube", Text = Receipt(entry) }));
            }
            if (entry.Status == "Aberta" && resources.GatewayEnabled && entry.Charge is { } charge)
            {
                if (!string.IsNullOrEmpty(charge.Invoice) && Uri.TryCreate(charge.Invoice, UriKind.Absolute, out var invoice) && invoice.Scheme == "https")
                    ActionButton("Abrir fatura do Asaas", async () => { await Launcher.Default.OpenAsync(invoice); });
                else if (charge.GatewayState == "unknown")
                    Line("Emissão aguardando conferência da tesouraria. Atualize a situação antes de tentar novamente.");
                else
                {
                    var method = Choices("Forma de pagamento", ["PIX", "BOLETO"]);
                    ActionButton("Emitir cobrança", async () =>
                    {
                        var result = await api.SubmitAsync("recursos/emitir-pagamento", new()
                        {
                            ["id"] = charge.Id.ToString(CultureInfo.InvariantCulture), ["method"] = method.SelectedItem as string ?? ""
                        });
                        await DisplayAlertAsync("Pagamento", result.Message, "OK");
                        await Reload();
                    });
                }
            }
        }
    }

    private string Receipt(Item entry) => $"REGISTRO DE PAGAMENTO NO CLUBE\n{panel.Club}\nAssociado: {panel.Name}\n{entry.Description}\n{entry.Reference}\nValor: {Money(entry.Amount)}\nVencimento: {entry.Due:dd/MM/yyyy}\nRecebimento registrado: {PaidDate(entry.Paid!)}\nSituação: paga\nConsulte o clube para informações sobre o recebimento.";
    private static string PaidDate(string value) => DateTime.Parse(value, CultureInfo.InvariantCulture).ToString(value.Contains('T') ? "dd/MM/yyyy HH:mm" : "dd/MM/yyyy", PtBr);
    private static string Money(long value) => (value / 100m).ToString("C", PtBr);
}
