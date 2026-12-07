using System.Globalization;
using System.Net;

namespace Clubes.App;

internal sealed class ResourcesPage : FormPage
{
    private readonly ClubeApi api;
    private Resources resources;
    private string section = "Início";
    private string eventSearch = "";
    private static readonly CultureInfo PtBr = CultureInfo.GetCultureInfo("pt-BR");

    public ResourcesPage(ClubeApi api, Resources resources, string initialSection = "Início") : base("Meu clube")
    {
        this.api = api;
        this.resources = resources;
        section = initialSection;
        Render();
    }

    private async Task Open(string next)
    {
        if (next == "Cobranças")
        {
            var financialPanel = await api.PanelAsync();
            var financialResources = await api.ResourcesAsync();
            var financialSummary = await api.SummaryAsync();
            await Navigation.PushAsync(new FinancePage(api, financialPanel, financialResources, financialSummary));
            return;
        }
        resources = await api.ResourcesAsync();
        section = next;
        Render();
        ScrollToTop();
    }

    private async Task Submit(string action, Dictionary<string,string> fields)
    {
        var result = await api.SubmitAsync("recursos/" + action, fields);
        await DisplayAlertAsync("Meu clube", result.Message, "OK");
        await Open(section);
    }

    private void Render()
    {
        Form.Clear();
        if (section == "Início")
        {
            Heading("Tudo do seu clube");
            foreach (var name in resources.Active ? new[] { "Carteirinha", "Espaços", "Inscrições", "Contratos", "Cobranças", "Avisos" } : new[] { "Contratos", "Avisos" })
            {
                var target = name;
                ActionButton(name, () => Open(target));
            }
            return;
        }
        ActionButton("Voltar aos módulos", () => Open("Início"));
        Heading(section);
        if (section == "Carteirinha") Cards();
        if (section == "Espaços") Spaces();
        if (section == "Inscrições") Activities();
        if (section == "Contratos") Contracts();
        if (section == "Cobranças") Charges();
        if (section == "Avisos") Notices();
        ActionButton("Atualizar", () => Open(section));
    }

    private void Cards()
    {
        Line("O QR vale por 90 segundos. Toque em Atualizar antes de apresentar à portaria.");
        foreach (var card in resources.Cards)
        {
            Heading(card.Name);
            Line($"{card.Relation} · Matrícula {card.Number}");
            Form.Add(new WebView
            {
                HeightRequest = 265,
                Source = new HtmlWebViewSource { Html = $"<html><meta name='viewport' content='width=device-width,initial-scale=1'><body style='margin:0;text-align:center;background:white'><img style='width:240px;height:240px' alt='QR de acesso' src='{WebUtility.HtmlEncode(card.Qr)}'></body></html>" }
            });
            Field("Código de acesso", new Editor { Text = card.Code, IsReadOnly = true, HeightRequest = 80 });
            ActionButton("Copiar código de acesso", async () =>
            {
                await Clipboard.Default.SetTextAsync(card.Code);
                await DisplayAlertAsync("Carteirinha", "Código copiado. Ele é temporário; atualize a carteirinha antes de apresentar à portaria.", "OK");
            });
        }
        if (resources.Cards.Length == 0) Line("A carteirinha fica disponível após a aprovação do cadastro.");
        else ActionButton("Revogar códigos anteriores", async () =>
        {
            if (await DisplayAlertAsync("Renovar QR", "Deseja invalidar os códigos emitidos para você e seus dependentes?", "Renovar", "Voltar"))
                await Submit("renovar-qr", new());
        });
    }

    private void Spaces()
    {
        foreach (var space in resources.Spaces)
        {
            Heading(space.Name);
            Line($"{space.Kind} · {space.Capacity} pessoas · {(space.Fee / 100m).ToString("C",PtBr)}");
            Line($"Cancelamento até {space.CancelHours} horas antes do início.");
        }
        if (resources.Spaces.Length == 0) { Line("Nenhum espaço disponível."); return; }
        Heading("Pedir reserva");
        var picker = Field("Espaço", new Picker { ItemsSource = resources.Spaces.Select(s=>s.Name).ToList(), SelectedIndex = 0 });
        var purpose = Field("Finalidade", new Entry { MaxLength = 200 });
        var day = DateTime.Today.AddDays(1);
        var start = Field("Início", new DatePicker { Date = day, MinimumDate = DateTime.Today, Format = "dd/MM/yyyy" });
        var clock = Field("Hora de início", new TimePicker { Time = TimeSpan.FromHours(12), Format = "HH:mm" });
        var end = Field("Término", new DatePicker { Date = day, MinimumDate = DateTime.Today, Format = "dd/MM/yyyy" });
        var endClock = Field("Hora de término", new TimePicker { Time = TimeSpan.FromHours(14), Format = "HH:mm" });
        ActionButton("Enviar pedido", async () =>
        {
            if (picker.SelectedIndex < 0) throw new InvalidOperationException("Selecione um espaço.");
            var result = await api.SubmitAsync("reservas", new()
            {
                ["space"] = resources.Spaces[picker.SelectedIndex].Id.ToString(CultureInfo.InvariantCulture),
                ["purpose"] = purpose.Text ?? "", ["starts"] = Instant(start,clock), ["ends"] = Instant(end,endClock)
            });
            await DisplayAlertAsync("Reserva",result.Message,"OK");
            await Open(section);
        });
    }

    private static string Instant(DatePicker day, TimePicker clock)
    {
        if (day.Date is not DateTime date || clock.Time is not TimeSpan time)
            throw new InvalidOperationException("Preencha as datas e os horários.");
        return date.Date.Add(time).ToString("yyyy-MM-dd'T'HH:mm",CultureInfo.InvariantCulture);
    }

    private void Activities()
    {
        var search = Field("Buscar evento", new Entry { Text = eventSearch, Placeholder = "Nome, descrição ou público", MaxLength = 200 });
        ActionButton("Filtrar eventos", () =>
        {
            eventSearch = search.Text?.Trim() ?? "";
            Render();
            return Task.CompletedTask;
        });
        var events = resources.Events.Where(e => string.IsNullOrEmpty(eventSearch) || $"{e.Name} {e.Description} {e.Target}".Contains(eventSearch, StringComparison.OrdinalIgnoreCase)).ToArray();
        foreach (var activity in events)
        {
            Divider();
            Heading(activity.Name);
            Line($"{activity.Starts:dd/MM/yyyy HH:mm} até {activity.Ends:dd/MM/yyyy HH:mm}");
            Line(activity.SpaceName ?? "Local a confirmar com o clube");
            if (!string.IsNullOrWhiteSpace(activity.Description)) Line(activity.Description);
            Line("Público: " + activity.Target);
            Line($"{Math.Max(0, activity.Capacity - activity.Occupied)} vaga(s) disponível(is) de {activity.Capacity}.");
            Line($"Por pessoa: {(activity.Fee/100m).ToString("C",PtBr)}");
            Line($"Cancelamento até {activity.Starts.AddHours(-activity.CancelHours):dd/MM/yyyy HH:mm}.");
            if (resources.Registrations.Any(r => r.EventId == activity.Id && r.Status == "Confirmada"))
                Line("Você já tem uma inscrição confirmada neste evento.");
            else if (activity.Occupied >= activity.Capacity) Line("Vagas esgotadas.");
            else
            {
                var people = Field("Pessoas",new Entry { Text = "1", Keyboard = Keyboard.Numeric });
                ActionButton("Confirmar inscrição",()=>Submit("inscrever",new()
                {
                    ["id"] = activity.Id.ToString(CultureInfo.InvariantCulture), ["people"] = people.Text ?? ""
                }));
            }
        }
        Heading("Minhas inscrições");
        foreach (var registration in resources.Registrations)
        {
            Line($"{registration.Name} · {registration.People} pessoa(s) · {registration.Status}");
            Line($"Início: {registration.Starts:dd/MM/yyyy HH:mm}");
            if (registration.Status == "Confirmada") ActionButton("Cancelar inscrição",async () =>
            {
                if (await DisplayAlertAsync("Cancelar inscrição","Deseja cancelar a inscrição?", "Cancelar inscrição", "Voltar"))
                    await Submit("cancelar-inscricao",new() { ["id"] = registration.Id.ToString(CultureInfo.InvariantCulture) });
            });
        }
        if (events.Length == 0) Line("Nenhum evento futuro encontrado com esta busca.");
    }

    private void Contracts()
    {
        foreach (var contract in resources.Contracts)
        {
            Heading($"Contrato #{contract.Id} · {contract.Status}");
            Line($"{(contract.Amount/100m).ToString("C",PtBr)} por mês · 12 meses · Primeiro vencimento: {contract.FirstDue}");
            Line(contract.Terms);
            Line(contract.AutoRenew==1 ? "Renovação automática autorizada, com o mesmo valor e termos." : "Renovação automática desativada.");
            var renewal = contract.Status == "Proposta" ? Choices("Autorizar renovação automática por mais 12 meses, com o mesmo valor e termos?",new[] { "Não", "Sim" }) : null;
            if (contract.Status == "Proposta") ActionButton("Registrar aceite",async () =>
            {
                if (await DisplayAlertAsync("Aceite da proposta", "Você leu e concorda com os termos desta proposta?", "Li e concordo", "Voltar"))
                    await Submit("aceitar-contrato",new() { ["id"] = contract.Id.ToString(CultureInfo.InvariantCulture), ["agree"] = "sim", ["auto_renew"] = renewal?.SelectedIndex==1 ? "1" : "0" });
            });
            if (contract.Status == "Aprovado") ActionButton(contract.AutoRenew==1 ? "Desativar renovação automática" : "Autorizar renovação automática",async () =>
            {
                var enabling=contract.AutoRenew==0;
                if (await DisplayAlertAsync("Renovação automática",enabling ? "Autoriza mais 12 meses com o mesmo valor e termos? Você pode desativar antes da renovação." : "Deseja desativar as próximas renovações deste contrato?",enabling ? "Autorizo" : "Desativar","Voltar"))
                    await Submit("renovacao",new() { ["id"] = contract.Id.ToString(CultureInfo.InvariantCulture), ["auto_renew"] = enabling ? "1" : "0", ["agree"] = "sim" });
            });
            Divider();
        }
        if (resources.Contracts.Length == 0) Line("Nenhuma proposta emitida.");
    }

    private void Charges()
    {
        Line(resources.GatewayEnabled ? (resources.GatewaySandbox ? "Asaas Sandbox · pagamentos de teste." : "Asaas Produção · pagamentos reais.") : "Recebimentos registrados pela tesouraria. Pix/boleto ainda não configurados.");
        foreach (var charge in resources.Charges)
        {
            Heading(charge.Description);
            Line($"{(charge.Amount/100m).ToString("C",PtBr)} · {charge.Status} · Vencimento: {charge.Due}");
            if (resources.GatewayEnabled && charge.Status == "Aberta")
            {
                if (charge.Invoice is not null && Uri.TryCreate(charge.Invoice,UriKind.Absolute,out var invoice) && invoice.Scheme == "https")
                    ActionButton("Abrir fatura do Asaas",async () => { await Launcher.Default.OpenAsync(invoice); });
                else
                {
                    var method = Choices("Forma de pagamento",new[] { "PIX", "BOLETO" });
                    ActionButton("Emitir cobrança",()=>Submit("emitir-pagamento",new()
                    {
                        ["id"] = charge.Id.ToString(CultureInfo.InvariantCulture), ["method"] = (string)method.SelectedItem
                    }));
                }
            }
        }
        if (resources.Charges.Length == 0) Line("Nenhuma parcela ou taxa emitida.");
    }

    private void Notices()
    {
        var promotions = Choices("Receber divulgações do clube",new[] { "Sim", "Não" }, resources.Preferences.Promotions==1 ? 0 : 1);
        var email = Choices("Autorizar avisos no e-mail cadastrado",new[] { "Não", "Sim" },resources.Preferences.EmailEnabled);
        var whatsapp = Choices("Autorizar avisos no WhatsApp cadastrado",new[] { "Não", "Sim" },resources.Preferences.WhatsappEnabled);
        Line("Os canais externos dependem da configuração do clube e valem para os próximos avisos.");
        ActionButton("Salvar preferências",()=>Submit("preferencias",new() { ["promotions"] = promotions.SelectedIndex==0 ? "1" : "0", ["email_enabled"] = email.SelectedIndex==1 ? "1" : "0", ["whatsapp_enabled"] = whatsapp.SelectedIndex==1 ? "1" : "0" }));
        foreach (var notice in resources.Notices)
        {
            Heading(notice.Title + (notice.ReadAt is null ? " · Novo" : ""));
            Line(notice.Body);
            if (notice.ReadAt is null) ActionButton("Marcar como lido",()=>Submit("lido",new() { ["id"] = notice.Id.ToString(CultureInfo.InvariantCulture) }));
        }
        if (resources.Notices.Length == 0) Line("Nenhum aviso recebido.");
    }
}
