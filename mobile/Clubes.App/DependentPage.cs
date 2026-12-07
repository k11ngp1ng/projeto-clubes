using System.Globalization;

namespace Clubes.App;

internal sealed class DependentPage : FormPage
{
    private readonly ClubeApi api;
    private readonly Dependent? dependent;

    public DependentPage(ClubeApi api, Dependent? dependent = null) : base(dependent is null ? "Novo dependente" : "Editar dependente")
    {
        this.api = api;
        this.dependent = dependent;
        Heading(dependent is null ? "Cadastrar dependente" : dependent.Name);
        var name = Field("Nome completo", new Entry { Text = dependent?.Name, MaxLength = 200 });
        var birth = Field("Nascimento", new DatePicker { Date = dependent?.Birth.ToDateTime(TimeOnly.MinValue), MaximumDate = DateTime.Today, Format = "dd/MM/yyyy" });
        var relation = Field("Parentesco", new Entry { Text = dependent?.Relation, MaxLength = 200 });
        ActionButton("Salvar dependente", async () =>
        {
            if (birth.Date is not DateTime birthday) throw new InvalidOperationException("Preencha o nascimento.");
            var fields = new Dictionary<string, string>
            {
                ["name"] = name.Text ?? "", ["birth"] = birthday.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture),
                ["relation"] = relation.Text ?? ""
            };
            if (dependent is not null) fields["id"] = dependent.Id.ToString(CultureInfo.InvariantCulture);
            var result = await api.SubmitAsync("conta/dependentes", fields);
            await DisplayAlertAsync("Dependente", result.Message, "OK");
            await Navigation.PopAsync();
        });
        if (dependent is not null) ActionButton("Desvincular dependente", async () =>
        {
            if (!await DisplayAlertAsync("Desvincular dependente", "A carteirinha deste dependente deixará de autorizar acesso. O histórico já registrado será preservado. Deseja continuar?", "Desvincular", "Voltar")) return;
            var result = await api.SubmitAsync($"conta/dependentes/{dependent.Id}/remover", new());
            await DisplayAlertAsync("Dependente", result.Message, "OK");
            await Navigation.PopAsync();
        });
    }
}
