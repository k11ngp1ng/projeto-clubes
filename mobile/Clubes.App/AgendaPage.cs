namespace Clubes.App;

internal sealed class AgendaPage : FormPage
{
    private readonly ClubeApi api;
    private readonly Space[] spaces;
    private int selected;
    private DateTime day = DateTime.Today.AddDays(1);
    private AgendaDay agenda;

    public AgendaPage(ClubeApi api, Space[] spaces, AgendaDay agenda) : base("Agenda dos espaços")
    {
        this.api = api;
        this.spaces = spaces;
        this.agenda = agenda;
        selected = Math.Max(0, Array.FindIndex(spaces, s => s.Id == agenda.SpaceId));
        day = DateTime.Parse(agenda.Date, System.Globalization.CultureInfo.InvariantCulture);
        Render();
    }

    private void Render()
    {
        Form.Clear();
        Heading("Agenda dos espaços");
        var picker = Field("Espaço", new Picker { ItemsSource = spaces.Select(s => s.Name).ToList(), SelectedIndex = selected });
        var date = Field("Dia da consulta", new DatePicker { Date = day, Format = "dd/MM/yyyy" });
        ActionButton("Consultar agenda", async () =>
        {
            if (picker.SelectedIndex < 0 || date.Date is not DateTime chosen) throw new InvalidOperationException("Escolha espaço e data.");
            selected = picker.SelectedIndex;
            day = chosen;
            agenda = await api.AgendaAsync(spaces[selected].Id, day);
            Render();
        });
        var space = spaces[selected];
        InfoCard(agenda.SpaceName, day.ToString("dd/MM/yyyy"), $"Capacidade: {space.Capacity} pessoas · Taxa: {(space.Fee / 100m).ToString("C", System.Globalization.CultureInfo.GetCultureInfo("pt-BR"))}");
        Line($"Antecedência para reservar: {space.MinHours} horas a {space.MaxDays} dias. Cancelamento até {space.CancelHours} horas antes.");
        Heading("Horários ocupados");
        foreach (var entry in agenda.Entries)
        {
            Divider();
            Line(entry.Label);
            Line($"{entry.Starts:dd/MM HH:mm} até {entry.Ends:dd/MM HH:mm}");
        }
        if (agenda.Entries.Length == 0) Line("Nenhuma reserva aprovada ou evento ocupa este espaço neste dia.");
        Line("A disponibilidade é conferida novamente ao enviar e aprovar a reserva. Pedidos ainda pendentes não bloqueiam a agenda.");
    }
}
