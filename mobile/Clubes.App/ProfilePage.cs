namespace Clubes.App;

internal sealed class ProfilePage : FormPage
{
    private readonly ClubeApi api;
    private MemberAccount account;

    public ProfilePage(ClubeApi api, MemberAccount account) : base("Meu cadastro")
    {
        this.api = api;
        this.account = account;
        Render();
    }

    private void Render()
    {
        Form.Clear();
        Heading("Meus dados");
        Line($"Matrícula {account.MemberNumber} · {account.Profile.Category} · {account.Profile.Status}");
        if (!string.IsNullOrWhiteSpace(account.Profile.Cpf)) Line("CPF: " + account.Profile.Cpf);
        Line("Categoria, CPF e situação são mantidos pela secretaria/presidência.");
        var person = account.Profile;
        var name = Field("Nome completo", new Entry { Text = person.Name, MaxLength = 200 });
        var email = Field("E-mail de entrada", new Entry { Text = person.Email, Keyboard = Keyboard.Email, MaxLength = 200 });
        var current = Field("Senha atual (somente se alterar o e-mail)", new Entry { IsPassword = true, MaxLength = 128 });
        var phone = Field("Telefone", new Entry { Text = person.Phone, Keyboard = Keyboard.Telephone, MaxLength = 200 });
        var birthday = DateTime.TryParse(person.Birth, out var parsedBirth) ? parsedBirth : (DateTime?)null;
        var birth = Field("Nascimento", new DatePicker { Date = birthday, MaximumDate = DateTime.Today, Format = "dd/MM/yyyy" });
        var address = Field("Endereço", new Entry { Text = person.Address, MaxLength = 200 });
        var district = Field("Bairro", new Entry { Text = person.District, MaxLength = 200 });
        var city = Field("Cidade", new Entry { Text = person.City, MaxLength = 200 });
        string[] states = ["", "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO"];
        var state = Choices("UF", states, Math.Max(0, Array.IndexOf(states, person.Uf)));
        var sex = Field("Sexo / gênero", new Entry { Text = person.Sex, MaxLength = 200 });
        var civil = Field("Estado civil", new Entry { Text = person.Civil, MaxLength = 200 });
        var interests = Field("Interesses", new Editor { Text = person.Interests, MaxLength = 300, HeightRequest = 90 });
        ActionButton("Salvar meus dados", async () =>
        {
            var result = await api.SubmitAsync("conta/perfil", new()
            {
                ["name"] = name.Text ?? "", ["email"] = email.Text ?? "", ["current_password"] = current.Text ?? "",
                ["phone"] = phone.Text ?? "", ["birth"] = birth.Date?.ToString("yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture) ?? "",
                ["address"] = address.Text ?? "", ["district"] = district.Text ?? "", ["city"] = city.Text ?? "",
                ["uf"] = state.SelectedItem as string ?? "", ["sex"] = sex.Text ?? "", ["civil"] = civil.Text ?? "",
                ["interests"] = interests.Text ?? ""
            });
            account = await api.AccountAsync();
            await DisplayAlertAsync("Meu cadastro", result.Message, "OK");
            Render();
            ScrollToTop();
        });
        Divider();
        Heading("Contato do meu clube");
        Line(account.Club.Name);
        Line($"{account.Club.Address} · {account.Club.District} · {account.Club.City}/{account.Club.Uf}");
        Line(account.Club.Phone + " · " + account.Club.Email);
        ActionButton("Copiar contatos do clube", async () =>
        {
            await Clipboard.Default.SetTextAsync($"{account.Club.Name}\n{account.Club.Phone}\n{account.Club.Email}\n{account.Club.Address} · {account.Club.City}/{account.Club.Uf}");
            await DisplayAlertAsync("Clube", "Contatos copiados.", "OK");
        });
    }
}
