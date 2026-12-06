% FIG2_LEARNING_CURVE  How training progressed.
%
% Mean absolute error (L1, in log2 units) on the training data and on the
% held-out validation data after each epoch. Training stops when validation
% error has not improved for 8 epochs; the model from the best epoch is kept.
% If validation error rose while training error kept falling, the model would
% be memorising the training data (overfitting).
S = pw_style();
[T, ~] = pw_read('history.csv');          % epoch, train_l1, val_l1
ep = T(:, 1);

h = pw_figure(S);
ax = axes(h);
hold(ax, 'on');
p1 = plot(ax, ep, T(:, 2), '-', 'Color', S.blue, 'LineWidth', S.lw);
p2 = plot(ax, ep, T(:, 3), '-', 'Color', S.orange, 'LineWidth', S.lw);
[vbest, ib] = min(T(:, 3));
plot(ax, ep(ib), vbest, 'o', 'MarkerSize', 7, 'MarkerFaceColor', S.orange, ...
     'MarkerEdgeColor', 'w', 'LineWidth', 1);
pw_axes(ax, S);
xlim(ax, [1 max(ep)]);
xlabel(ax, 'epoch', 'Color', S.ink2);
ylabel(ax, 'mean |log_2 error|  (1 = off by 2×)', 'Color', S.ink2);
legend(ax, [p1 p2], {'training data', 'validation data'}, ...
       'Location', 'northeast', 'Box', 'off', 'TextColor', S.ink);
text(ax, ep(ib), vbest + 0.12, sprintf('best epoch (%d): this model is kept', ep(ib)), ...
     'HorizontalAlignment', 'center', 'VerticalAlignment', 'bottom', ...
     'Color', S.ink, 'FontSize', S.font - 1);
title(ax, 'BurstNet learning curve', 'Color', S.ink, 'FontWeight', 'normal');
pw_save(h, 'fig2_learning_curve');
