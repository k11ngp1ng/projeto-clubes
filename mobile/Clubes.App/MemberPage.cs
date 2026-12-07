using System.Globalization;

namespace Clubes.App;

internal sealed class MemberPage : FormPage
{
    private readonly ClubeApi api;
    private Panel panel;
    private HomeSummary summary;
    private Resources? resources;
    private bool appeared;
    private int bookingFilter;
    private enum Section { Home, Bookings, Tickets, Dues, Dependents, Events, Account }
    private Section section;
    private static readonly CultureInfo PtBr = CultureInfo.GetCultureInfo("pt-BR");

    public MemberPage(ClubeApi api, Panel panel, HomeSummary summary) : base("Área do sócio")
    {
        this.api = api;
        this.panel = panel;
        this.summary = summary;
        Render();
    }

    private async Task Open(Section next)
    {
        var panelTask = api.PanelAsync();
        var summaryTask = api.SummaryAsync();
        await Task.WhenAll(panelTask, summaryTask);
        panel = await panelTask;
        summary = await summaryTask;
        section = panel.Status == "ativo" ? next : Section.Home;
        if (section == Section.Bookings) resources = await api.ResourcesAsync();
        Render();
        ScrollToTop();
    }

    protected override async void OnAppearing()
    {
        base.OnAppearing();
        if (!appeared) { appeared = true; return; }
        try { await Open(section); }
        catch (Exception e) when (e is HttpRequestException or TaskCanceledException or System.Text.Json.JsonException or InvalidOperationException)
        {
            await DisplayAlertAsync("Atualização", "Não foi possível atualizar os dados. Confira a conexão e use Atualizar para tentar novamente.", "OK");
        }
    }

    private async Task OpenModule(string target) =>
        await Navigation.PushAsync(new ResourcesPage(api, await api.ResourcesAsync(), target));

    private async Task OpenFinance()
    {
        var data = await api.ResourcesAsync();
        var updatedPanel = await api.PanelAsync();
        var updatedSummary = await api.SummaryAsync();
        await Navigation.PushAsync(new FinancePage(api, updatedPanel, data, updatedSummary));
    }

    private void Render()
    {
        Form.Clear();
        if (section == Section.Home)
        {
            Heading("Olá, " + panel.Name.Split(' ')[0]);
            Line(panel.Club);
            Line($"{panel.Name} · {panel.Category}");
            if (panel.Status == "ativo")
            {
                Line(panel.Vote ? "Com direito a voto" : "Sem direito a voto");
                InfoCard("Meu financeiro · em aberto", (summary.OpenAmount / 100m).ToString("C", PtBr), "Vencido: " + (summary.OverdueAmount / 100m).ToString("C", PtBr));
                InfoCard("Meu clube em dia", $"{summary.ActiveBookings} reserva(s) · {summary.UnreadNotices} aviso(s) novo(s)", $"{summary.ActiveDependents} dependente(s) · {summary.PendingContracts} proposta(s) para consultar");
                if (summary.BlockedReservations) Line("Há pendências financeiras que bloqueiam novas reservas. Consulte seu financeiro ou a tesouraria.");
                ActionButton("Minha carteirinha", () => OpenModule("Carteirinha"));
                ActionButton("Reservas e agenda", () => Open(Section.Bookings));
                ActionButton("Meu financeiro", OpenFinance);
                ActionButton("Eventos e inscrições", () => OpenModule("Inscrições"));
                ActionButton($"Avisos · {summary.UnreadNotices} não lido(s)", () => OpenModule("Avisos"));
                ActionButton("Atendimento à presidência", () => Open(Section.Tickets));
                ActionButton("Meus dependentes", () => Open(Section.Dependents));
                ActionButton("Meus contratos", () => OpenModule("Contratos"));
                ActionButton("Meu cadastro e contato do clube", async () => await Navigation.PushAsync(new ProfilePage(api, await api.AccountAsync())));
                ActionButton("Minha conta e aparência", () => Open(Section.Account));
                ActionButton("Carteirinha, contratos e avisos", async () =>
                    await Navigation.PushAsync(new ResourcesPage(api, await api.ResourcesAsync())));
            }
            else
            {
                Line(panel.Status == "pendente" ? "Aguardando aprovação da presidência." : panel.Status == "suspenso" ? "Cadastro suspenso. Procure a presidência." : "Cadastro recusado pela presidência.");
                ActionButton("Consultar propostas e avisos", async () =>
                    await Navigation.PushAsync(new ResourcesPage(api, await api.ResourcesAsync())));
                ActionButton("Conferir meu cadastro", async () => await Navigation.PushAsync(new ProfilePage(api, await api.AccountAsync())));
            }
        }
        else
        {
            ActionButton("Voltar ao início", () => Open(Section.Home));
            if (section == Section.Bookings) Bookings();
            if (section == Section.Tickets) Tickets();
            if (section == Section.Dues) Dues();
            if (section == Section.Dependents) Dependents();
            if (section == Section.Events) Events();
            if (section == Section.Account) Account();
        }
        ActionButton("Atualizar", () => Open(section));
        ActionButton("Sair", async () =>
        {
            try { await api.LogoutAsync(); }
            catch (Exception e) when (e is HttpRequestException or TaskCanceledException or System.Text.Json.JsonException or InvalidOperationException) { }
            finally { api.Dispose(); Window!.Page = App.Login(); }
        });
    }

    private void Bookings()
    {
        Heading("Reservas e agenda");
        var spaces = resources?.Spaces ?? [];
        if (spaces.Length > 0) ActionButton("Consultar agenda dos espaços", async () =>
        {
            var agenda = await api.AgendaAsync(spaces[0].Id, DateTime.Today.AddDays(1));
            await Navigation.PushAsync(new AgendaPage(api, spaces, agenda));
        });
        if (summary.BlockedReservations) Line("Procure a tesouraria para regularizar as pendências antes de pedir uma nova reserva.");
        else if (spaces.Length > 0)
        {
            var picker = Field("Espaço da reserva", new Picker { ItemsSource = spaces.Select(s => $"{s.Name} · {(s.Fee / 100m).ToString("C", PtBr)}").ToList(), SelectedIndex = 0 });
            Line("Consulte a agenda e as regras do espaço antes de enviar. A presidência analisa cada pedido.");
            var purpose = Field("Finalidade", new Entry { MaxLength = 200 });
            var tomorrow = DateTime.Today.AddDays(1);
            var start = Field("Data de início", new DatePicker { Date = tomorrow, MinimumDate = DateTime.Today, Format = "dd/MM/yyyy" });
            var startTime = Field("Hora de início", new TimePicker { Time = TimeSpan.FromHours(12), Format = "HH:mm" });
            var end = Field("Data de término", new DatePicker { Date = tomorrow, MinimumDate = DateTime.Today, Format = "dd/MM/yyyy" });
            var endTime = Field("Hora de término", new TimePicker { Time = TimeSpan.FromHours(14), Format = "HH:mm" });
            ActionButton("Enviar pedido de reserva", async () =>
            {
                if (picker.SelectedIndex < 0) throw new InvalidOperationException("Escolha o espaço.");
                var result = await api.SubmitAsync("reservas", new()
                {
                    ["space"] = spaces[picker.SelectedIndex].Id.ToString(CultureInfo.InvariantCulture),
                    ["purpose"] = purpose.Text ?? "", ["starts"] = Instant(start, startTime), ["ends"] = Instant(end, endTime)
                });
                await DisplayAlertAsync("Reserva", result.Message, "OK");
                await Open(Section.Bookings);
            });
        }
        else Line("Nenhum espaço disponível para reserva.");
        Heading("Minhas reservas");
        string[] filters = ["Todas", "Pendente", "Aprovada", "Recusada", "Cancelada"];
        var filter = Choices("Situação da reserva", filters, bookingFilter);
        ActionButton("Filtrar reservas", () =>
        {
            bookingFilter = Math.Max(0, filter.SelectedIndex);
            Render();
            return Task.CompletedTask;
        });
        var bookings = panel.Bookings.Where(b => bookingFilter == 0 || b.Status == filters[bookingFilter]).ToArray();
        if (bookings.Length == 0) Line("Nenhuma reserva com esta situação.");
        foreach (var item in bookings)
        {
            Divider();
            Heading(item.SpaceName ?? "Espaço do clube");
            Line($"{item.Purpose} · {item.Status}");
            Line($"{item.Starts:dd/MM/yyyy HH:mm} até {item.Ends:dd/MM/yyyy HH:mm}");
            var cancelHours = spaces.FirstOrDefault(s => s.Id == item.SpaceId)?.CancelHours ?? 0;
            if ((item.Status is "Pendente" or "Aprovada") && item.Starts > DateTime.Now && item.Starts - DateTime.Now >= TimeSpan.FromHours(cancelHours))
                ActionButton("Cancelar reserva", async () =>
                {
                    if (!await DisplayAlertAsync("Cancelar reserva", "Deseja cancelar este pedido e liberar o horário?", "Cancelar reserva", "Voltar")) return;
                    var result = await api.SubmitAsync("reservas/cancelar", new() { ["id"] = item.Id.ToString(CultureInfo.InvariantCulture) });
                    await DisplayAlertAsync("Reserva", result.Message, "OK");
                    await Open(Section.Bookings);
                });
            else if (item.Status is "Pendente" or "Aprovada") Line("O prazo para cancelamento desta reserva já terminou.");
        }
    }

    private void Dependents()
    {
        Heading("Meus dependentes");
        Line("Cadastre, corrija os dados e acompanhe as carteirinhas dos seus dependentes.");
        ActionButton("Adicionar dependente", async () => await Navigation.PushAsync(new DependentPage(api)));
        if (panel.Dependents.Length == 0) Line("Nenhum dependente cadastrado.");
        foreach (var dependent in panel.Dependents)
        {
            Divider();
            Heading(dependent.Name);
            Line($"{dependent.Relation} · {dependent.Birth:dd/MM/yyyy}");
            ActionButton("Editar ou desvincular", async () => await Navigation.PushAsync(new DependentPage(api, dependent)));
        }
    }

    private void Events()
    {
        Heading("Eventos do clube");
        if (panel.Events.Length == 0) Line("Nenhum evento futuro publicado.");
        foreach (var item in panel.Events)
        {
            Divider();
            Line(item.Name);
            Line($"{item.Starts:dd/MM/yyyy HH:mm} · {item.Audience}");
            Line(item.Target);
        }
    }

    private void Account()
    {
        Heading("Aparência");
        ThemeChoice();
        Divider();
        Heading("Alterar minha senha");
        var current = Field("Senha atual", new Entry { IsPassword = true, MaxLength = 128 });
        var password = Field("Nova senha (mínimo de 8 caracteres)", new Entry { IsPassword = true, MaxLength = 128 });
        var confirm = Field("Confirme a nova senha", new Entry { IsPassword = true, MaxLength = 128 });
        ActionButton("Salvar nova senha", async () =>
        {
            var result = await api.SubmitAsync("senha", new()
            {
                ["current_password"] = current.Text ?? "", ["password"] = password.Text ?? "",
                ["confirm_password"] = confirm.Text ?? ""
            });
            await DisplayAlertAsync("Minha conta", result.Message, "OK");
            await Open(Section.Home);
        });
    }

    private static string Instant(DatePicker day, TimePicker clock)
    {
        if (day.Date is not DateTime date || clock.Time is not TimeSpan time)
            throw new InvalidOperationException("Preencha as datas e os horários da reserva.");
        return date.Date.Add(time).ToString("yyyy-MM-dd'T'HH:mm", CultureInfo.InvariantCulture);
    }

    private void Tickets()
    {
        Heading("Solicitações e reclamações");
        var kind = Choices("Tipo", ["Solicitação", "Reclamação"]);
        var body = Field("Mensagem", new Editor { HeightRequest = 95, MaxLength = 2000 });
        ActionButton("Enviar à presidência", async () =>
        {
            var result = await api.SubmitAsync("mensagens", new()
            {
                ["kind"] = (string)kind.SelectedItem, ["body"] = body.Text ?? ""
            });
            body.Text = "";
            await DisplayAlertAsync("Atendimento", result.Message, "OK");
            await Open(Section.Tickets);
        });
        Heading("Minhas mensagens");
        if (panel.Tickets.Length == 0) Line("Nenhuma mensagem enviada.");
        foreach (var ticket in panel.Tickets)
        {
            Divider();
            Line($"{ticket.Kind} · {ticket.Created:dd/MM/yyyy}");
            Line(ticket.Body);
            Line(ticket.Reply is null ? "Aguardando resposta." : $"Presidência · {ticket.Reply}");
        }
    }

    private void Dues()
    {
        Heading("Minhas mensalidades");
        if (panel.Dues.Length == 0) Line("Nenhuma mensalidade lançada.");
        foreach (var due in panel.Dues)
        {
            Divider();
            Line($"{due.Period[5..]}/{due.Period[..4]} · {(due.Amount / 100m).ToString("C", PtBr)}");
            Line(due.Paid is null ? "Em aberto" : $"Paga em {DateOnly.Parse(due.Paid, CultureInfo.InvariantCulture):dd/MM/yyyy}");
        }
    }
}
