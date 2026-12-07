using System.Text.Json;

namespace Clubes.App;

internal class FormPage : ContentPage
{
    internal static readonly Color Green = Color.FromArgb("#155D49");
    protected readonly VerticalStackLayout Form = new() { Spacing = 12, Padding = 20, MaximumWidthRequest = 660 };
    private bool working;
    private readonly ScrollView scroll;
    private readonly ActivityIndicator progress;

    protected FormPage(string title)
    {
        Title = title;
        this.SetAppThemeColor(BackgroundColorProperty, AppColors.LightBackground, AppColors.DarkBackground);
        scroll = new ScrollView { Content = Form };
        progress = new ActivityIndicator { IsVisible = false, IsRunning = false, Color = Green,
            HorizontalOptions = LayoutOptions.Center, VerticalOptions = LayoutOptions.Center };
        progress.SetAppThemeColor(ActivityIndicator.ColorProperty, AppColors.LightHeading, AppColors.DarkHeading);
        var root = new Grid();
        root.Add(scroll);
        root.Add(progress);
        Content = root;
    }

    protected void Heading(string text)
    {
        var label = new Label { Text = text, FontAttributes = FontAttributes.Bold, FontSize = 22 };
        label.SetAppThemeColor(Label.TextColorProperty, AppColors.LightHeading, AppColors.DarkHeading);
        Form.Add(label);
    }

    protected void Line(string text)
    {
        var label = new Label { Text = text, FontSize = 16 };
        label.SetAppThemeColor(Label.TextColorProperty, AppColors.LightText, AppColors.DarkText);
        Form.Add(label);
    }

    protected T Field<T>(string label, T input) where T : View
    {
        var group = new VerticalStackLayout { Spacing = 2 };
        var caption = new Label { Text = label, FontSize = 14 };
        caption.SetAppThemeColor(Label.TextColorProperty, AppColors.LightMuted, AppColors.DarkMuted);
        group.Add(caption);
        input.SetAppThemeColor(BackgroundColorProperty, AppColors.LightSurface, AppColors.DarkSurface);
        switch (input)
        {
            case InputView text:
                text.SetAppThemeColor(InputView.TextColorProperty, AppColors.LightText, AppColors.DarkText);
                text.SetAppThemeColor(InputView.PlaceholderColorProperty, AppColors.LightMuted, AppColors.DarkMuted);
                break;
            case Picker picker:
                picker.SetAppThemeColor(Picker.TextColorProperty, AppColors.LightText, AppColors.DarkText);
                picker.SetAppThemeColor(Picker.TitleColorProperty, AppColors.LightMuted, AppColors.DarkMuted);
                break;
            case DatePicker date:
                date.SetAppThemeColor(DatePicker.TextColorProperty, AppColors.LightText, AppColors.DarkText);
                break;
            case TimePicker time:
                time.SetAppThemeColor(TimePicker.TextColorProperty, AppColors.LightText, AppColors.DarkText);
                break;
        }
        if (input is Entry { IsPassword: true })
            SemanticProperties.SetHint(input, label);
        else
            SemanticProperties.SetDescription(input, label);
        group.Add(input);
        Form.Add(group);
        return input;
    }

    protected Picker Choices(string label, IList<string> options, int selected = 0) =>
        Field(label, new Picker { ItemsSource = options.ToList(), SelectedIndex = selected });

    protected void ThemeChoice()
    {
        var picker = Choices("Tema do aplicativo", ["Seguir o sistema", "Claro", "Escuro"], AppColors.ThemeIndex);
        picker.SelectedIndexChanged += (_, _) => AppColors.SelectTheme(picker.SelectedIndex);
    }

    protected void ScrollToTop() => _ = scroll.ScrollToAsync(0, 0, false);

    protected void InfoCard(string title, string value, string? detail = null)
    {
        var titleLabel = new Label { Text = title, FontSize = 13 };
        titleLabel.SetAppThemeColor(Label.TextColorProperty, AppColors.LightMuted, AppColors.DarkMuted);
        var valueLabel = new Label { Text = value, FontSize = 24, FontAttributes = FontAttributes.Bold };
        valueLabel.SetAppThemeColor(Label.TextColorProperty, AppColors.LightText, AppColors.DarkText);
        var contents = new VerticalStackLayout { Spacing = 5, Children = { titleLabel, valueLabel } };
        if (detail is not null)
        {
            var description = new Label { Text = detail, FontSize = 12 };
            description.SetAppThemeColor(Label.TextColorProperty, AppColors.LightMuted, AppColors.DarkMuted);
            contents.Add(description);
        }
        var card = new Border { Padding = 16, Content = contents, StrokeThickness = 1,
            StrokeShape = new Microsoft.Maui.Controls.Shapes.RoundRectangle { CornerRadius = 12 } };
        card.SetAppThemeColor(BackgroundColorProperty, AppColors.LightSurface, AppColors.DarkSurface);
        card.SetAppTheme<Brush>(Border.StrokeProperty, new SolidColorBrush(Color.FromArgb("#D5E1DB")), new SolidColorBrush(Color.FromArgb("#3B5648")));
        Form.Add(card);
    }

    protected void ActionButton(string label, Func<Task> action)
    {
        var button = new Button { Text = label, BackgroundColor = Green, TextColor = Colors.White, CornerRadius = 8 };
        button.Clicked += async (_, _) =>
        {
            if (working) return;
            working = true;
            Form.IsEnabled = false;
            progress.IsVisible = progress.IsRunning = true;
            try { await action(); }
            catch (Exception e) when (e is HttpRequestException or TaskCanceledException or JsonException or InvalidOperationException)
            {
                var message = e is InvalidOperationException ? e.Message :
                    "Não foi possível concluir o pedido. Confira o endereço e se o servidor do projeto está aberto.";
                await DisplayAlertAsync("Projeto Clubes", message, "OK");
            }
            finally { Form.IsEnabled = true; progress.IsVisible = progress.IsRunning = false; working = false; }
        };
        Form.Add(button);
    }

    protected void Divider()
    {
        var divider = new BoxView { HeightRequest = 1 };
        divider.SetAppThemeColor(BoxView.ColorProperty, Color.FromArgb("#D5E1DB"), Color.FromArgb("#3B5648"));
        Form.Add(divider);
    }
}
